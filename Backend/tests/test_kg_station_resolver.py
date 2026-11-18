# -*- coding: utf-8 -*-
"""KHOAN-KG-TRAM-V1 (M2): shared KG station/machine/line resolver, layer (i).

Sample KG is hand-written from the events recorded in kem/ (SOAT-TEST-
PROMPT-0711.md table A, kho-du-lieu-MES.md E46/E47): air leak test
stations with TMS-029-0001 / TMS-030-0001, FINAL INSPECTION CASE
(TMS-FI-C, no machine), Laser printer on CA01 / MO01 / RA01 / SA01,
EOL test machine (TMS-035, one machine). No real warehouse data is copied.
Run (from Backend): python tests/test_kg_station_resolver.py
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

from app.planner import kg_station_resolver as kg  # noqa: E402
from app.adapters import dw_reader, eq_raw_api, scan_count_service as scs  # noqa: E402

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
    return {"node_type": node_type, "node_id": node_id, "code": code, "name": name, "state": "RUNNING", "aliases": []}


def edge(src_type, src_id, dst_type, dst_id):
    return {"src_type": src_type, "src_id": src_id, "rel": "chua", "dst_type": dst_type, "dst_id": dst_id}


NODES = [
    node("line", 1, "CA01", "CA01"), node("line", 2, "MO01", "MO01"),
    node("line", 3, "RA01", "RA01"), node("line", 4, "SA01", "SA01"),
    node("process", 10, "P-FINAL-CA", "Final inspection CA"),
    node("process", 11, "P-FINAL-MO", "Final inspection MO"),
    node("process", 12, "P-AIR1", "Air leak CA"), node("process", 15, "P-AIR2", "Air leak CA 2"),
    node("process", 14, "P-EOL", "EOL test"),
    node("process", 20, "P-LASER-CA", "Laser CA"), node("process", 21, "P-LASER-MO", "Laser MO"),
    node("process", 22, "P-LASER-RA", "Laser RA"), node("process", 23, "P-LASER-SA", "Laser SA"),
    node("process", 30, "P-WASH-CA", "Washing CA"), node("process", 31, "P-WASH-MO", "Washing MO"),
    node("work_station", 100, "TMS-FI-C", "FINAL INSPECTION CASE"),
    node("work_station", 101, "TMS-FI-M", "FINAL INSPECTION MOTOR"),
    node("work_station", 102, "TMS-035", "EOL test machine"),
    node("work_station", 103, "WS-AIRLEAK-1", "Air leak test 1"),
    node("work_station", 104, "WS-AIRLEAK-2", "Air leak test 2"),
    node("work_station", 110, "WS-LASER-CA", "Laser printer"),
    node("work_station", 111, "WS-LASER-MO", "Laser printer"),
    node("work_station", 112, "WS-LASER-RA", "Laser printer"),
    node("work_station", 113, "WS-LASER-SA", "Laser printer"),
    node("work_station", 120, "WS-WASH-CA", "Washing station"),
    node("work_station", 121, "WS-WASH-MO", "Washing machine"),
    node("equipment_id", 200, "TMS-035-0001", "EOL test machine"),
    node("equipment_id", 201, "TMS-029-0001", "CAS01-110 (Air Leak Test)"),
    node("equipment_id", 202, "TMS-030-0001", "CAS01-111 (Air Leak Test)"),
    node("equipment_id", 210, "TMS-LP-CA", "Laser printer CA"),
    node("equipment_id", 211, "TMS-LP-MO", "Laser printer MO"),
    node("equipment_id", 212, "TMS-LP-RA", "Laser printer RA"),
    node("equipment_id", 213, "TMS-LP-SA", "Laser printer SA"),
]
EDGES = [
    edge("line", 1, "process", 10), edge("line", 2, "process", 11),
    edge("line", 1, "process", 12), edge("line", 1, "process", 15), edge("line", 1, "process", 14),
    edge("line", 1, "process", 20), edge("line", 2, "process", 21),
    edge("line", 3, "process", 22), edge("line", 4, "process", 23),
    edge("line", 1, "process", 30), edge("line", 2, "process", 31),
    edge("process", 10, "work_station", 100), edge("process", 11, "work_station", 101),
    edge("process", 14, "work_station", 102), edge("process", 12, "work_station", 103),
    edge("process", 15, "work_station", 104), edge("process", 20, "work_station", 110),
    edge("process", 21, "work_station", 111), edge("process", 22, "work_station", 112),
    edge("process", 23, "work_station", 113), edge("process", 30, "work_station", 120),
    edge("process", 31, "work_station", 121),
    edge("work_station", 102, "equipment_id", 200), edge("work_station", 103, "equipment_id", 201),
    edge("work_station", 104, "equipment_id", 202), edge("work_station", 110, "equipment_id", 210),
    edge("work_station", 111, "equipment_id", 211), edge("work_station", 112, "equipment_id", 212),
    edge("work_station", 113, "equipment_id", 213),
]
INDEX = {"factory": "FAC01", "version": "sample", "nodes": NODES, "edges": EDGES}

# V2 (S2 T2): the real KG reuses one node_id across node types AND calls a
# machine "equipment" (B ten_loai_kg), while the first sample above uses
# globally unique ids and the level spelling "equipment_id". INDEX_DUP
# mirrors the real shape S2 reported: id 28 is at once an equipment
# (TMS-029-0001), a process (P-28) and a work_station (TMS-029).
INDEX_DUP = {"factory": "FAC01", "version": "sample-dup-id", "nodes": [
    node("line", 1, "CA01", "CA01"), node("line", 2, "MO01", "MO01"),
    node("process", 28, "P-28", "Process 28"),
    node("process", 29, "P-OTHER", "Other process"),
    node("work_station", 28, "TMS-029", "Station TMS-029"),
    node("work_station", 40, "WS-OTHER", "Other station"),
    node("equipment", 28, "TMS-029-0001", "CAS01-110 (Air Leak Test)"),
    node("equipment", 31, "TMS-030-0001", "Other machine"),
], "edges": [
    edge("line", 1, "process", 28), edge("line", 2, "process", 29),
    edge("process", 28, "work_station", 28), edge("process", 29, "work_station", 40),
    edge("work_station", 28, "equipment", 28), edge("work_station", 40, "equipment", 31),
]}


def resolver_cases():
    r = kg.resolve(INDEX, "Air leak test 1")
    check("station with machine: single", r["status"] == "single", str(r))
    check("station with machine: equipment TMS-029-0001", kg.equipment_codes(INDEX, r["nodes"]) == ["TMS-029-0001"], str(r))
    check("station with machine: station code", kg.station_codes(INDEX, r["nodes"]) == ["WS-AIRLEAK-1"], str(r))
    r = kg.resolve(INDEX, "TMS-029-0001")
    check("machine resolves up to parent station", r["status"] == "single" and kg.station_codes(INDEX, r["nodes"]) == ["WS-AIRLEAK-1"], str(r))
    r = kg.resolve(INDEX, "trạm final", line_code="CA01")
    check("station without machine, line narrows: single TMS-FI-C", r["status"] == "single" and kg.station_codes(INDEX, r["nodes"]) == ["TMS-FI-C"], str(r))
    check("station without machine: no equipment", kg.equipment_codes(INDEX, r["nodes"]) == [], str(r))
    r = kg.resolve(INDEX, "trạm final")
    check("bare final matches two lines -> ambiguous", r["status"] == "ambiguous", str(r))
    r = kg.resolve(INDEX, "Laser printer")
    check("Laser printer on 4 lines, same name -> grouped", r["status"] == "grouped" and len(r["stations"]) == 4, str(r))
    check("grouped Laser: 4 machines", len(kg.equipment_codes(INDEX, r["nodes"])) == 4, str(r))
    r = kg.resolve(INDEX, "máy airleak")
    check("airleak machines share line CA01 -> grouped", r["status"] == "grouped" and len(r["nodes"]) == 2, str(r))
    check("airleak grouped: both machine codes", sorted(kg.equipment_codes(INDEX, r["nodes"])) == ["TMS-029-0001", "TMS-030-0001"], str(r))
    r = kg.resolve(INDEX, "washing")
    check("washing on two lines, different names -> ambiguous", r["status"] == "ambiguous", str(r))
    r = kg.resolve(INDEX, "trạm EOL hôm nay")
    check("EOL is the EOL test machine station", r["status"] == "single" and kg.station_codes(INDEX, r["nodes"]) == ["TMS-035"], str(r))
    r = kg.resolve(INDEX, "EOLE")
    check("EOLE: no exact match, suggests EOL test machine", r["status"] == "suggest" and kg.describe(r["suggestions"][0]).startswith("EOL test machine"), str(r))
    r = kg.resolve(INDEX, "XYZ99")
    check("XYZ99: not in catalogue, no suggestion", r["status"] == "not_found" and r["suggestions"] == [], str(r))
    r = kg.resolve(INDEX, "máy airleak", only_machine=True)
    check("only_machine keeps the two machines", r["status"] == "grouped" and len(r["equipment"]) == 2, str(r))
    r = kg.resolve(INDEX, "trạm EOL", only_machine=True)
    check("only_machine on a station with a machine returns that machine", r["status"] == "single" and kg.equipment_codes(INDEX, r["nodes"]) == ["TMS-035-0001"], str(r))
    r = kg.resolve(INDEX, "trạm final", line_code="CA01", only_machine=True)
    check("only_machine with a station-only match reports stations_only", r["status"] == "stations_only", str(r))


VN7 = timezone(timedelta(hours=7))
T0 = datetime(2026, 10, 22, 6, 0, tzinfo=VN7)
T1 = datetime(2026, 10, 23, 6, 0, tzinfo=VN7)


def dup_id_cases():
    # S2 T2: the machine code must resolve to the MACHINE even though a
    # station and a process share its id 28, and the machine type is the
    # real KG spelling "equipment", not the level spelling "equipment_id".
    r = kg.resolve(INDEX_DUP, "TMS-029-0001")
    check("dup id: machine code resolves to the machine", r["status"] == "single" and len(r["nodes"]) == 1 and r["nodes"][0].get("code") == "TMS-029-0001", str(r))
    check("dup id: machine resolves up to station TMS-029", kg.station_codes(INDEX_DUP, r["nodes"]) == ["TMS-029"], str(r))
    check("dup id: machine code kept", kg.equipment_codes(INDEX_DUP, r["nodes"]) == ["TMS-029-0001"], str(r))
    check("dup id: machine parent process is P-28", kg.process_codes(INDEX_DUP, r["nodes"]) == ["P-28"], str(r))
    check("dup id: equipment ids stay [28]", kg.equipment_ids(INDEX_DUP, r["nodes"]) == [28], str(r))
    r = kg.resolve(INDEX_DUP, "TMS-029")
    check("dup id: station code resolves to the station", r["status"] == "single" and kg.station_codes(INDEX_DUP, r["nodes"]) == ["TMS-029"], str(r))
    check("dup id: station keeps its machine", kg.equipment_codes(INDEX_DUP, r["nodes"]) == ["TMS-029-0001"], str(r))
    r = kg.resolve(INDEX_DUP, "Process 28")
    check("dup id: process by name covers its station + machine", r["status"] == "single" and kg.station_codes(INDEX_DUP, r["nodes"]) == ["TMS-029"] and kg.equipment_codes(INDEX_DUP, r["nodes"]) == ["TMS-029-0001"], str(r))
    r = kg.resolve(INDEX_DUP, "TMS-029-0001")
    maint_rows = [{"equipment_id": 28, "planned": 1}, {"equipment_id": 29, "planned": 1}, {"equipment_id": 999, "planned": 1}]
    kept = kg.filter_rows_by_nodes(INDEX_DUP, r["nodes"], maint_rows, station_key="", equipment_key="equipment_id")
    check("dup id: maintenance row 29 (a process id) must not match", len(kept) == 1 and kept[0]["equipment_id"] == 28, str(kept))


def _fake_loader(factory):
    async def _load(_factory):
        return INDEX
    return _load


def _install_fake_readers():
    async def scan_all(factory, codes, a, b):
        return {"serials": 10 * len(codes), "unlabeled": 0, "manual_rows": 0, "manual_qty": 0, "dropped_rows": 0, "cutoff": T1, "snapshot": "x"}
    async def raw(factory, ids, a, b):
        return {"serials": 9 * len(ids), "unlabeled": 0, "manual_rows": 0, "manual_qty": 0, "dropped_rows": 0, "cutoff": T1, "snapshot": "x"}
    dw_reader.scan_all_serials, dw_reader.raw_serials = scan_all, raw


def scan_count_cases():
    # The scan node comes from khung.doi_tuong only (E312); "text" is
    # kept as the question wording, never read for the node. Frame shape
    # follows the real ticket bct-SR05-B106 (tram EOLE). A line object
    # (XYZ99) is not a scan node, so chay reports it as not in catalogue.
    _install_fake_readers()
    plan = {"filters": {"factoryCode": "FAC01"}, "args": {"day": "2026-10-22"}, "text": "bao nhiêu số serial đi qua trạm Air leak test 1 hôm nay", "locale": "vi",
            "khung": {"doi_tuong": [{"loai": "tram", "nguyen_van": "Air leak test 1"}]}}
    out = run(scs.chay(plan, index_loader=_fake_loader("FAC01")))
    check("dem_serial station with machine: two sources", out["result"]["source1"]["serials"] == 10 and out["result"]["source2"]["serials"] == 9, str(out["result"]))
    check("dem_serial station with machine: gap -1", out["result"]["gap"] == -1, str(out["result"]))
    plan["text"] = "từ sáng tới giờ line CA01 có bao nhiêu serial đi qua trạm final ?"
    plan["args"] = {"day": "2026-10-22", "line": "CA01"}
    plan["khung"] = {"doi_tuong": [{"loai": "tram", "nguyen_van": "final"}]}
    out = run(scs.chay(plan, index_loader=_fake_loader("FAC01")))
    check("dem_serial station without machine: only source (i)", out["result"]["source1"]["serials"] == 10 and out["result"]["source2"] is None and out["result"]["source2_reason"] == "no_machine", str(out["result"]))
    plan["text"] = "bao nhiêu số serial qua trạm Laser printer hôm nay"
    plan["args"] = {"day": "2026-10-22"}
    plan["khung"] = {"doi_tuong": [{"loai": "tram", "nguyen_van": "Laser printer"}]}
    out = run(scs.chay(plan, index_loader=_fake_loader("FAC01")))
    check("dem_serial grouped Laser: total over 4 stations", out["result"]["source1"]["serials"] == 40, str(out["result"]))
    check("dem_serial grouped Laser: 1 total + 4 detail rows", len(out["rows"]) == 5, str(len(out["rows"])))
    check("dem_serial grouped Laser: detail names each station", "WS-LASER-CA" in out["chat_text"] and "WS-LASER-SA" in out["chat_text"], out["chat_text"])
    plan["text"] = "bao nhiêu số serial đi qua trạm EOLE hôm nay"
    plan["khung"] = {"doi_tuong": [{"loai": "tram", "nguyen_van": "EOLE"}]}
    try:
        run(scs.chay(plan, index_loader=_fake_loader("FAC01")))
        check("EOLE asks with a suggestion", False)
    except scs.ScanClarify as e:
        check("EOLE asks with a suggestion", "EOL test machine" in e.text("vi") and "Không có trạm" in e.text("vi"), e.text("vi"))
    plan["text"] = "sản lượng line XYZ99 hôm nay"
    plan["khung"] = {"doi_tuong": [{"loai": "line", "nguyen_van": "XYZ99"}]}
    try:
        run(scs.chay(plan, index_loader=_fake_loader("FAC01")))
        check("XYZ99 reports not in catalogue", False)
    except scs.ScanClarify as e:
        check("XYZ99 reports not in catalogue", "chưa có trong danh mục" in e.text("vi"), e.text("vi"))
    plan["text"] = "bao nhiêu số serial qua trạm washing hôm nay"
    plan["khung"] = {"doi_tuong": [{"loai": "tram", "nguyen_van": "washing"}]}
    try:
        run(scs.chay(plan, index_loader=_fake_loader("FAC01")))
        check("washing asks to choose", False)
    except scs.ScanClarify as e:
        check("washing asks to choose", "Washing station" in e.text("vi") and "Washing machine" in e.text("vi"), e.text("vi"))


def other_tools_cases():
    r = kg.resolve(INDEX, "máy airleak")
    defect_rows = [
        {"workstation_code": "WS-AIRLEAK-1", "qty": 3},
        {"workstation_code": "WS-AIRLEAK-2", "qty": 5},
        {"workstation_code": "TMS-FI-C", "qty": 7},
    ]
    kept = kg.filter_rows_by_nodes(INDEX, r["nodes"], defect_rows)
    check("loi: airleak defects totalled over both stations", sum(x["qty"] for x in kept) == 8 and len(kept) == 2, str(kept))
    check("loi: per-station detail kept", {x["workstation_code"] for x in kept} == {"WS-AIRLEAK-1", "WS-AIRLEAK-2"}, str(kept))
    loss_rows = [
        {"workstation_code": "WS-AIRLEAK-1", "equipment_code": "TMS-029-0001", "minutes": 30},
        {"workstation_code": "WS-AIRLEAK-2", "equipment_code": "TMS-030-0001", "minutes": 12},
        {"workstation_code": "TMS-FI-C", "equipment_code": "", "minutes": 99},
    ]
    kept = kg.filter_rows_by_nodes(INDEX, r["nodes"], loss_rows)
    check("dung_may: airleak stops totalled", sum(x["minutes"] for x in kept) == 42, str(kept))
    r1 = kg.resolve(INDEX, "Air leak test 1")
    kept = kg.filter_rows_by_nodes(INDEX, r1["nodes"], loss_rows)
    check("dung_may: one station keeps only its row", len(kept) == 1 and kept[0]["minutes"] == 30, str(kept))
    pm_rows = [
        {"equipment": "TMS-029-0001", "planned": 1, "done": 1},
        {"equipment": "TMS-030-0001", "planned": 1, "done": 0},
        {"equipment": "TMS-035-0001", "planned": 1, "done": 1},
    ]
    kept = kg.filter_rows_by_nodes(INDEX, r["nodes"], pm_rows, station_key="", equipment_key="equipment")
    check("bao_tri: airleak stations keep only their machines", len(kept) == 2, str(kept))
    maint_rows = [{"equipment_id": 201, "planned": 1}, {"equipment_id": 202, "planned": 1}, {"equipment_id": 999, "planned": 1}]
    kept = kg.filter_rows_by_nodes(INDEX, r["nodes"], maint_rows, station_key="", equipment_key="equipment_id")
    check("bao_tri: equipment_id key matches KG node ids (fact_maintenance)", len(kept) == 2, str(kept))



def extract_cases():
    # T5: ten go trong cau hoi chi doc o day, boi resolver chung (tu
    # danh dau tu ten_loai trong ontology, ranh gioi ten do KG quyet
    # dinh). Ky vong viet tay theo de-bai E46/E47/E50.
    check("extract: may airleak", kg.extract_typed_name("lỗi của máy airleak hôm qua", INDEX) == ("airleak", False))
    check("extract: khong nhac tram", kg.extract_typed_name("lỗi hôm qua", INDEX) is None)
    check("extract: may = may so luong", kg.extract_typed_name("có mấy lỗi hôm qua", INDEX) is None)
    check("extract: tram EOL", kg.extract_typed_name("bao nhiêu số serial qua trạm EOL hôm nay", INDEX) == ("eol", False))
    check("extract: ma may explicit", kg.extract_typed_name("máy TMS-029-0001 dừng bao lâu", INDEX) == ("tms-029-0001", True))
    check("extract: chi line", kg.extract_typed_name("lỗi line CA01 hôm qua", INDEX) is None)
    check("extract: may washing", kg.extract_typed_name("lỗi của máy washing hôm qua", INDEX) == ("washing", False))
    check("extract: ten day du 4 tu", kg.extract_typed_name("lỗi của máy air leak test 1 hôm qua", INDEX) == ("air leak test 1", False))
    check("extract: may khong ten sau", kg.extract_typed_name("dừng máy hôm qua", INDEX) is None)
    check("extract: EOLE goi y", kg.extract_typed_name("lỗi của máy EOLE hôm qua", INDEX) == ("eole", False))
    check("extract: may khong dau", kg.extract_typed_name("loi cua may airleak hom qua", INDEX) == ("airleak", False))
    check("extract: tram khong dau", kg.extract_typed_name("bao nhieu serial qua tram EOL hom nay", INDEX) == ("eol", False))
    check("extract: tu go sai cuoi cum", kg.extract_typed_name("máy air leak testt hôm qua", INDEX) == ("air leak", False))


def marker_gate_cases():
    # T6: resolve_for_plan loads the KG index only when the ticket names
    # a station / machine in khung.doi_tuong, the real-ticket shape
    # (sample bct-SR05-B106: {"loai": "tram", "nguyen_van": "EOLE"});
    # the raw question text never speaks here (E312), so a station-less
    # ticket never touches the warehouse for an index it cannot use.
    from app.adapters import station_scope as ss
    calls = []
    def loader(factory):
        calls.append(factory)
        return INDEX
    def frame(kind, name):
        return {"loai": kind, "nguyen_van": name}
    def plan_for(text, frame_item=None):
        plan = {"filters": {"factoryCode": "FAC01"}, "raw_query": text}
        if frame_item is not None:
            plan["khung"] = {"doi_tuong": [frame_item]}
        return plan
    for text in ("lỗi hôm qua", "dừng line", "có mấy lỗi hôm qua", "dừng máy"):
        calls.clear()
        check("gate: no marker %r -> None, loader 0" % text,
              run(ss.resolve_for_plan(plan_for(text), index_loader=loader)) is None and len(calls) == 0, str(calls))
    check("gate: has_type_marker dung may", kg.has_type_marker("dừng máy") is False)
    check("gate: has_type_marker may airleak", kg.has_type_marker("lỗi của máy airleak hôm qua") is True)
    check("gate: has_type_marker may so luong", kg.has_type_marker("có mấy lỗi hôm qua") is False)
    calls.clear()
    got = run(ss.resolve_for_plan(plan_for("lỗi của máy airleak hôm qua", frame("may", "airleak")), index_loader=loader))
    check("gate: marker + name -> scope, loader 1", isinstance(got, dict) and got.get("kind") == "scope" and len(calls) == 1, str(got))
    calls.clear()
    got = run(ss.resolve_for_plan(plan_for("máy TMS-029-0001 dừng bao lâu", frame("may", "TMS-029-0001")), index_loader=loader))
    check("gate: marker + code -> scope, loader 1", isinstance(got, dict) and got.get("kind") == "scope" and len(calls) == 1, str(got))
    calls.clear()
    got = run(ss.resolve_for_plan(plan_for("lỗi của máy EOLE hôm qua", frame("may", "EOLE")), index_loader=loader))
    check("gate: marker + near name -> clarify, loader 1", isinstance(got, dict) and got.get("kind") == "clarify" and len(calls) == 1, str(got))
    calls.clear()
    got = run(ss.resolve_for_plan({"filters": {"factoryCode": "FAC01", "equipment": "TMS-029-0001"}}, index_loader=loader))
    check("gate: plan signal -> scope, loader 1", isinstance(got, dict) and got.get("kind") == "scope" and len(calls) == 1, str(got))


if __name__ == "__main__":
    resolver_cases()
    extract_cases()
    marker_gate_cases()
    dup_id_cases()
    scan_count_cases()
    other_tools_cases()
    print("DAT %d / %d" % (n - fails, n))
    sys.exit(1 if fails else 0)
