# -*- coding: utf-8 -*-
"""KHOAN-KG-TRAM-V2 (M2): loi + dung_may through the shared KG resolver, layer (i).

Sample KG is the hand-written one from test_kg_station_resolver.py (air leak
test stations with TMS-029-0001 / TMS-030-0001, FINAL INSPECTION CASE
TMS-FI-C with no machine, Laser printer on CA01 / MO01 / RA01 / SA01, EOL
test machine). Expectations come from de-bai.md (E46/E47/E50) and the
recorded events in kem/, with hand-written numbers. No real warehouse data.
Run (from Backend): python tests/test_kg_station_loi_dung.py
"""
import asyncio
import io
import os
import sys
from datetime import date

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout.reconfigure(encoding="utf-8")  # khong boc lai buffer: wrapper cu bi thu hoi se dong stdout

from test_kg_station_resolver import INDEX  # noqa: E402  (sample KG only)
from app.adapters import dw_reader, station_scope as ss  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.adapters.mes_api_adapter import defect_recs_from_station_rows, lift_defect_workstation  # noqa: E402
from app.adapters.oee_service import filter_loss_data  # noqa: E402
from app.planner import kg_station_resolver as kg  # noqa: E402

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


async def _fake_index(factory):
    return INDEX


_MES_MODE = {"found": {}, "error_types": set()}


def _install_mes(found=None, error_types=()):
    """Fake live MES catalogue (V2 rule 3): found maps (node_type, code)
    to a name; error_types raise RuntimeError like a failed catalogue
    call; anything else answers 'not found' (catalogue reached, no code)."""
    from app.adapters import mes_catalog
    _MES_MODE["found"] = dict(found or {})
    _MES_MODE["error_types"] = set(error_types)
    orig = mes_catalog.MesCatalogAdapter.lookup_code

    async def _lookup(self, factory, code):
        if self.node_type in _MES_MODE["error_types"]:
            raise RuntimeError("catalogue: fake connection failure")
        hit = _MES_MODE["found"].get((self.node_type, str(code)))
        return {"code": str(code), "name": hit} if hit is not None else None

    mes_catalog.MesCatalogAdapter.lookup_code = _lookup
    return orig


def _restore_mes(orig):
    from app.adapters import mes_catalog
    mes_catalog.MesCatalogAdapter.lookup_code = orig


def _plan(text, filters=None, doi=None):
    f = {"factoryCode": "TMS"}
    f.update(filters or {})
    plan = {"filters": f, "raw_query": text}
    if doi is not None:
        # Real-ticket shape (E312): the station / machine the LLM typed,
        # e.g. bct-SR05-B106 {"loai": "tram", "nguyen_van": "EOLE"}.
        plan["khung"] = {"doi_tuong": [{"loai": doi[0], "nguyen_van": doi[1]}]}
    return plan


def _frame(plan, kind=None, name=None):
    """Set (or clear, when kind is None) the khung.doi_tuong station signal of a fake plan."""
    if kind is None:
        plan.pop("khung", None)
    else:
        plan["khung"] = {"doi_tuong": [{"loai": kind, "nguyen_van": name}]}
    return plan


def query_cases():
    # T5: station_query only reads the plan (filters / args / khung);
    # a name in the raw question alone is no signal (E312), the frame
    # object names it (see test_kg_station_resolver.py extract cases).
    check("loi khong nhac tram: None", ss.station_query(_plan("lỗi hôm qua")) is None)
    check("khung tram: frame speaks", ss.station_query(_plan("lỗi hôm qua", doi=("tram", "airleak"))) == ("airleak", True))
    check("khung may: frame code speaks", ss.station_query(_plan("dừng bao lâu", doi=("may", "TMS-029-0001"))) == ("TMS-029-0001", True))
    check("khung line: not a station signal", ss.station_query(_plan("lỗi line CA01 hôm qua", doi=("line", "CA01"))) is None)
    check("ten trong cau tho: None", ss.station_query(_plan("lỗi của máy airleak hôm qua")) is None)
    check("may = may so luong: None", ss.station_query(_plan("có mấy lỗi hôm qua")) is None)
    check("equipment trong filters: explicit", ss.station_query(_plan("lỗi hôm qua", {"equipment": "airleak"})) == ("airleak", True))
    check("equipmentCode trong filters: explicit", ss.station_query(_plan("lỗi hôm qua", {"equipmentCode": "TMS-029-0001"})) == ("TMS-029-0001", True))
    check("node_code trong args: explicit", ss.station_query({"filters": {"factoryCode": "TMS"}, "args": {"node_code": "WS-AIRLEAK-1"}}) == ("WS-AIRLEAK-1", True))
    check("filters la list (B57): None, khong nem", ss.station_query({"filters": ["TMS"], "raw_query": "lỗi của máy airleak hôm qua"}) is None)
    check("filters la chuoi (B57): None, khong nem", ss.station_query({"filters": "TMS", "raw_query": "lỗi của máy airleak hôm qua"}) is None)
    check("may khong ten sau: None", ss.station_query(_plan("dừng máy hôm qua")) is None)


async def resolve_cases():
    r = await ss.resolve_scope("TMS", "airleak", False, index_loader=_fake_index)
    check("airleak grouped", r is not None and r["kind"] == "scope" and r["status"] == "grouped", str(r))
    check("airleak 2 tram", sorted(r["station_codes"]) == ["WS-AIRLEAK-1", "WS-AIRLEAK-2"], str(r))
    check("airleak 2 may", sorted(r["equipment_codes"]) == ["TMS-029-0001", "TMS-030-0001"], str(r))
    r = await ss.resolve_scope("TMS", "TMS-029-0001", True, index_loader=_fake_index)
    check("may len tram cha", r["kind"] == "scope" and r["station_codes"] == ["WS-AIRLEAK-1"], str(r))
    r = await ss.resolve_scope("TMS", "Air leak test 1", False, index_loader=_fake_index)
    check("tram co may: single", r["kind"] == "scope" and r["status"] == "single" and r["equipment_codes"] == ["TMS-029-0001"], str(r))
    r = await ss.resolve_scope("TMS", "TMS-FI-C", False, index_loader=_fake_index)
    check("tram khong may: single, khong equipment", r["kind"] == "scope" and r["station_codes"] == ["TMS-FI-C"] and r["equipment_codes"] == [], str(r))
    r = await ss.resolve_scope("TMS", "Laser printer", False, index_loader=_fake_index)
    check("Laser grouped 4 tram", r["kind"] == "scope" and len(r["station_codes"]) == 4, str(r))
    r = await ss.resolve_scope("TMS", "EOLE", False, index_loader=_fake_index)
    check("EOLE goi y", r["kind"] == "clarify" and r["reason"] == "suggest" and "EOL test machine" in r["text"] and "Kh\u00f4ng c\u00f3 tr\u1ea1m EOLE" in r["text"], str(r))
    # V2 rule 3: the fake catalogue answers 'not found' here, so the old
    # expectation (M9, reason not_found) is kept verbatim.
    orig = _install_mes()
    try:
        r = await ss.resolve_scope("TMS", "XYZ99", True, index_loader=_fake_index)
        check("XYZ99 explicit: khong co trong danh muc", r["kind"] == "clarify" and r["reason"] == "not_found" and "ch\u01b0a c\u00f3 trong danh m\u1ee5c" in r["text"], str(r))
    finally:
        _restore_mes(orig)
    # V2 rule 1: catalogue error -> one source-error line, then old M9.
    orig = _install_mes(error_types={"work_station", "equipment_id", "line", "process"})
    try:
        r = await ss.resolve_scope("TMS", "XYZ99", True, index_loader=_fake_index)
        check("XYZ99 explicit + MES loi: dong loi + M9 cu", r["kind"] == "clarify" and r["reason"] == "mes_unreachable" and r["text"].startswith(ktl.cau_loi_mes_unreachable("vi")) and "ch\u01b0a c\u00f3 trong danh m\u1ee5c" in r["text"], str(r))
    finally:
        _restore_mes(orig)
    # V2 rule 3: a work_station hit on the live catalogue scopes from it.
    orig = _install_mes({("work_station", "WS-NEW"): "New station"})
    try:
        r = await ss.resolve_scope("TMS", "WS-NEW", True, index_loader=_fake_index)
        check("WS-NEW tim thay tren MES: scope tu API", r["kind"] == "scope" and r["station_codes"] == ["WS-NEW"], str(r))
    finally:
        _restore_mes(orig)
    r = await ss.resolve_scope("TMS", "XYZ99", False, index_loader=_fake_index)
    check("XYZ99 tu cau tho: khong scope", r is None, str(r))
    r = await ss.resolve_scope("TMS", "washing", False, index_loader=_fake_index)
    check("washing hoi chon", r["kind"] == "clarify" and r["reason"] == "ambiguous" and "Washing station" in r["text"] and "Washing machine" in r["text"], str(r))
    r = await ss.resolve_scope("TMS", "final", False, line_code="CA01", index_loader=_fake_index)
    check("tram final + line CA01: TMS-FI-C", r["kind"] == "scope" and r["station_codes"] == ["TMS-FI-C"], str(r))
    r = await ss.resolve_scope("TMS", "airleak", False, index_loader=_fake_index)
    check("process cha cua tram airleak", sorted(r["process_codes"]) == ["P-AIR1", "P-AIR2"], str(r))

    async def _hong(factory):
        raise dw_reader.DwUnavailable("kho tat")
    r = await ss.resolve_scope("TMS", "airleak", False, index_loader=_hong)
    check("kho loi: fail-open, khong scope", r is None, str(r))


def row_cases():
    rows = [{"date": date(2026, 1, 5), "workstation_code": "WS-AIRLEAK-1", "process_code": "P-AIR1", "line_code": "CA01", "qty": 3.0},
            {"date": date(2026, 1, 5), "workstation_code": "WS-AIRLEAK-2", "process_code": "P-AIR2", "line_code": "CA01", "qty": 5.0}]
    recs = defect_recs_from_station_rows(rows)
    check("rec tram: tong 8 + giu workstationCode", sum(x["defectQty"] for x in recs) == 8.0 and {x["workstationCode"] for x in recs} == {"WS-AIRLEAK-1", "WS-AIRLEAK-2"}, str(recs))
    check("rec tram: ngay ISO + line", recs[0]["defectDate"] == "2026-01-05" and recs[0]["lineCode"] == "CA01", str(recs))
    api_rows = [{"processDefect": {"workStation": {"code": "WS-AIRLEAK-1", "process": {"line": {"code": "CA01"}}}, "defectQty": 2}, "defectQty": 2},
                {"processDefect": {"defectQty": 1}, "defectQty": 1}]
    lifted = lift_defect_workstation(api_rows)
    check("nang workstationCode tu API", lifted[0].get("workstationCode") == "WS-AIRLEAK-1" and "workstationCode" not in lifted[1], str(lifted))
    kept = kg.filter_rows_by_nodes(INDEX, kg.resolve(INDEX, "m\u00e1y airleak")["nodes"], lifted, station_key="workstationCode", equipment_key="")
    check("loi API: chi giu dong tram airleak", len(kept) == 1 and kept[0]["defectQty"] == 2, str(kept))
    scope = run(ss.resolve_scope("TMS", "airleak", False, index_loader=_fake_index))
    data = {"mc_loss": [{"equipment": "TMS-029-0001", "minutes": 30.0}, {"equipment": "TMS-035-0001", "minutes": 9.0}],
            "line_loss": [{"process": "P-AIR1", "minutes": 30.0}, {"process": "P-FINAL-CA", "minutes": 5.0}],
            "defects": [{"workstation_code": "WS-AIRLEAK-1", "qty": 1}, {"workstation_code": "TMS-FI-C", "qty": 2}]}
    out = filter_loss_data(data, scope)
    check("dung API: mc_loss chi may airleak", len(out["mc_loss"]) == 1 and out["mc_loss"][0]["minutes"] == 30.0, str(out))
    check("dung API: line_loss chi process airleak", len(out["line_loss"]) == 1 and out["line_loss"][0]["process"] == "P-AIR1", str(out))
    check("dung API: defects chi tram airleak", len(out["defects"]) == 1, str(out))
    bare = {"mc_loss": [{"minutes": 1.0}], "line_loss": [{"minutes": 2.0}]}
    check("thieu cot: fail-open, giu nguyen", filter_loss_data(bare, scope) == bare, str(filter_loss_data(bare, scope)))


class _FakeSupply:
    async def _dw_checked(self, plan, factory, month, read=None, period=None):
        got = await read("FAC01", month)
        return ("FAC01", {"snapshot": "01/02"}, got)


def _fake_defect_rows():
    return [{"date": date(2026, 1, 5), "workstation_code": "WS-AIRLEAK-1", "process_code": "P-AIR1", "line_code": "CA01", "qty": 3.0},
            {"date": date(2026, 1, 5), "workstation_code": "WS-AIRLEAK-2", "process_code": "P-AIR2", "line_code": "CA01", "qty": 5.0}]


def _fake_loss():
    rows = [{"date": "2026-01-05", "line_code": "CA01", "workstation_code": "WS-AIRLEAK-1", "equipment_code": "TMS-029-0001", "equipment_name": "CAS01-110", "process_code": "P-AIR1", "productivity": "Y", "count": 2, "minutes": 30.0, "bad_rows": 0, "bad_minutes": 0.0},
            {"date": "2026-01-05", "line_code": "CA01", "workstation_code": "WS-AIRLEAK-2", "equipment_code": "TMS-030-0001", "equipment_name": "CAS01-111", "process_code": "P-AIR2", "productivity": "Y", "count": 1, "minutes": 12.0, "bad_rows": 0, "bad_minutes": 0.0},
            {"date": "2026-01-05", "line_code": "CA01", "workstation_code": "TMS-FI-C", "equipment_code": "", "equipment_name": "", "process_code": "P-FINAL-CA", "productivity": "Y", "count": 1, "minutes": 99.0, "bad_rows": 0, "bad_minutes": 0.0}]
    cal = [{"process_code": "P-AIR1", "line_code": "CA01", "date": "2026-01-05", "shift": "DAY", "minutes": 480.0, "bad_rows": 0},
           {"process_code": "P-AIR2", "line_code": "CA01", "date": "2026-01-05", "shift": "DAY", "minutes": 480.0, "bad_rows": 0},
           {"process_code": "P-FINAL-CA", "line_code": "CA01", "date": "2026-01-05", "shift": "DAY", "minutes": 480.0, "bad_rows": 0}]
    return {"rows": rows, "cal": cal, "bad_rows": 0, "bad_minutes": 0.0, "cal_bad": 0, "snapshot": "01/02"}


async def defect_dw_cases():
    from app.adapters.mes_api_adapter import ApiDataAdapter
    import app.adapters.supply_service as supply
    saved = (supply.get_supply_service, dw_reader.enabled, dw_reader.defect_range, dw_reader.defects_by_station)
    calls = []

    async def fake_range(factory, frm, to):
        calls.append("range")
        return {"rows": [{"date": "2026-01-05", "line_code": "CA01", "model_code": "M1", "symptom_code": "S1", "symptom_name": "Scratch", "qty": 99.0}], "snapshot": "01/02"}

    async def fake_by_station(factory, codes, frm, to):
        calls.append(("station", sorted(codes)))
        return {"rows": _fake_defect_rows(), "snapshot": "01/02"}

    supply.get_supply_service = lambda: _FakeSupply()
    dw_reader.enabled = lambda: True
    dw_reader.defect_range = fake_range
    dw_reader.defects_by_station = fake_by_station
    try:
        adapter = ApiDataAdapter()
        eff = {"from": "2026-01-05", "to": "2026-01-05"}
        plan = {"template_id": "quality.process_defect.raw", "action": "statistic", "group_by": ["line"], "filters": {"factoryCode": "TMS"}, "raw_query": "l\u1ed7i c\u1ee7a m\u00e1y airleak h\u00f4m qua", "endpoint": "/process-defect/search-v2"}
        _frame(plan, "may", "airleak")
        recs = await adapter._defect_from_dw(plan, eff, index_loader=_fake_index)
        check("loi kho: airleak dung defects_by_station", recs is not None and ("station", ["WS-AIRLEAK-1", "WS-AIRLEAK-2"]) in calls and "range" not in calls, str(calls))
        check("loi kho: tong 8 kem chi tiet tram", recs is not None and sum(x["defectQty"] for x in recs) == 8.0 and {x["workstationCode"] for x in recs} == {"WS-AIRLEAK-1", "WS-AIRLEAK-2"}, str(recs))
        calls.clear()
        plan["raw_query"] = "l\u1ed7i h\u00f4m qua"
        _frame(plan)
        recs = await adapter._defect_from_dw(plan, eff, index_loader=_fake_index)
        check("loi kho: khong nhac tram dung defect_range", recs is not None and calls == ["range"] and sum(x["defectQty"] for x in recs) == 99.0, str(calls))
        calls.clear()
        plan["raw_query"] = "l\u1ed7i c\u1ee7a m\u00e1y airleak h\u00f4m qua"
        _frame(plan, "may", "airleak")
        plan["group_by"] = ["symptom"]
        recs = await adapter._defect_from_dw(plan, eff, index_loader=_fake_index)
        check("loi kho: nhom symptom -> nhuong duong API (None)", recs is None and calls == [], str(calls))
        plan["group_by"] = ["line"]
        plan["raw_query"] = "l\u1ed7i c\u1ee7a m\u00e1y EOLE h\u00f4m qua"
        _frame(plan, "may", "EOLE")
        recs = await adapter._defect_from_dw(plan, eff, index_loader=_fake_index)
        check("loi kho: EOLE goi y -> None khong goi kho", recs is None and calls == [], str(recs))
    finally:
        supply.get_supply_service, dw_reader.enabled, dw_reader.defect_range, dw_reader.defects_by_station = saved


async def load_dw_cases():
    from app.adapters.oee_service import get_oee_service
    import app.adapters.supply_service as supply
    saved = (supply.get_supply_service, dw_reader.enabled, dw_reader.loss_range)

    async def fake_loss(factory, scope, frm, to):
        return _fake_loss()

    supply.get_supply_service = lambda: _FakeSupply()
    dw_reader.enabled = lambda: True
    dw_reader.loss_range = fake_loss
    try:
        svc = get_oee_service()
        plan = {"filters": {"factoryCode": "TMS"}, "raw_query": "m\u00e1y airleak d\u1eebng bao l\u00e2u h\u00f4m qua"}
        _frame(plan, "may", "airleak")
        data = await svc._load_dw(plan, "TMS", "2026-01-05", "2026-01-05", "loss_machine", ["equipment"], index_loader=_fake_index)
        check("dung kho: airleak chi 2 may", data is not None and len(data["mc_loss"]) == 2 and sum(x["minutes"] for x in data["mc_loss"]) == 42.0, str(data))
        plan["raw_query"] = "d\u1eebng m\u00e1y h\u00f4m qua"
        _frame(plan)
        data = await svc._load_dw(plan, "TMS", "2026-01-05", "2026-01-05", "loss_machine", ["equipment"], index_loader=_fake_index)
        check("dung kho: khong nhac tram giu het", data is not None and len(data["mc_loss"]) == 3 and sum(x["minutes"] for x in data["mc_loss"]) == 141.0, str(data))
        plan["raw_query"] = "m\u00e1y EOLE d\u1eebng bao l\u00e2u"
        _frame(plan, "may", "EOLE")
        data = await svc._load_dw(plan, "TMS", "2026-01-05", "2026-01-05", "loss_machine", ["equipment"], index_loader=_fake_index)
        check("dung kho: EOLE goi y -> None (nhuong API)", data is None, str(data))
    finally:
        supply.get_supply_service, dw_reader.enabled, dw_reader.loss_range = saved


async def execute_clarify_cases():
    from app.adapters.mes_api_adapter import ApiDataAdapter
    from app.adapters.oee_service import get_oee_service
    saved = dw_reader.kg_index
    dw_reader.kg_index = _fake_index
    try:
        adapter = ApiDataAdapter()
        plan = {"template_id": "quality.process_defect.raw", "action": "statistic", "group_by": ["line"], "filters": {"factoryCode": "TMS"}, "raw_query": "l\u1ed7i c\u1ee7a m\u00e1y EOLE h\u00f4m qua", "endpoint": "/process-defect/search-v2", "locale": "vi"}
        _frame(plan, "may", "EOLE")
        rows = await adapter.execute(plan)
        check("loi execute: EOLE goi y -> [] khong goi MES", rows == [], str(rows))
        svc = get_oee_service()
        plan2 = {"filters": {"factoryCode": "TMS", "from": "2026-01-05", "to": "2026-01-05"}, "fixed_params": {"view": "loss_machine"}, "group_by": ["equipment"], "raw_query": "m\u00e1y EOLE d\u1eebng bao l\u00e2u", "locale": "vi"}
        _frame(plan2, "may", "EOLE")
        rows = await svc.execute(plan2)
        check("dung execute: EOLE goi y -> []", rows == [], str(rows))
    finally:
        dw_reader.kg_index = saved


if __name__ == "__main__":
    query_cases()
    run(resolve_cases())
    row_cases()
    run(defect_dw_cases())
    run(load_dw_cases())
    run(execute_clarify_cases())
    print("DAT %d / %d" % (n - fails, n))
    sys.exit(1 if fails else 0)
