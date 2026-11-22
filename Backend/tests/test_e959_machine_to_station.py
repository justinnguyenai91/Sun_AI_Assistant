# -*- coding: utf-8 -*-
"""KHOAN-E956-M2-MAY-LEN-TRAM-V1 (GS E959 + E960): a question naming one
machine is answered with its parent station's figures, never the whole
line's, and the first sentence says so.

Expectations come from the brief and hand computation, not product code:
the E942 fake KG (line L1, process P1, station STAMP 07 WS-STAMP-07
with machines EQ-1 / EQ-2, station OTHER STATION) and the probe
Backend/tests/probe_e956_v2.py numbers: production STAMP 07 = 10 + 20
= 30 (OTHER 100, whole line 130); defects STAMP 07 = 12; OEE STAMP 07:
planned 480 + 480 = 960, loss 60 + 180 = 240, operating 720, actual
30, ideal 30, defects 2 -> OA 75.0, OP 4.17, OQ 93.33, OEE 2.92;
machine downtime EQ-1 60, EQ-2 180 (whole line 240).

New sentence keys are proposed for ontology.yaml (S2 adds them, GS
E946); this file monkeypatches ktl._CAU with the triples, like test_e942
did for oee_tram_thieu_may. No Groq / MES / DB / Redis. Run from Backend:
python3 tests/test_e959_machine_to_station.py

V2 (S2, GS E959 (b)): the V1 checks only read data_notes.warnings()[0],
so with a single note a dau=False mutant still leaves the target note
first. _case_v2_first_sentence therefore assembles the real chat_text
with ktl.lap exactly as app.py does (khung, then truoc_chinh = dau notes
+ other truoc notes, then the main answer, then ghi_chu) and checks the
target note is the FIRST SENTENCE of that chat_text, in a turn that also
carries a second real note of the same path recorded after the target.
"""
import asyncio
import io
import json
import logging
import os
import re
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-e959", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false", "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}), "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1", "EXTERNAL_API_TOKEN": "tok-e959", "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://xe959:x@127.0.0.1:1/khong_co"}
os.environ.update(ENV)
for _k in ("HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN"):
    os.environ.pop(_k, None)
logging.disable(logging.CRITICAL)
from app.adapters import auth_plan, data_notes, dw_reader, mes_gateway, station_scope  # noqa: E402
from app.adapters.mes_api_adapter import ApiDataAdapter, defect_recs_from_station_rows  # noqa: E402
from app.adapters.oee_service import _Rows, get_oee_service  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402

FAILS = []
COUNT = [0]


def check(name, ok, detail=""):
    COUNT[0] += 1
    print(("DAT  " if ok else "SAI  ") + name + ("" if ok else " -> %r" % (detail,)))
    if not ok:
        FAILS.append(name)


def run(coro):
    return asyncio.run(coro)


# Proposed sentence keys (CAN-S2 in XONG.txt): may_len_tram with
# %(tram)s / %(may)s / %(chi_so)s, may_khong_tram_cha, and the
# loss_machine level label dung_may_theo_muc with %(muc)s / %(ten)s.
_NEW_CAU = {
    "may_len_tram": ("S\u1ed1 n\u00e0y l\u00e0 s\u1ed1 c\u1ee7a tr\u1ea1m %(tram)s (m\u00e1y %(may)s thu\u1ed9c tr\u1ea1m n\u00e0y; MES ghi %(chi_so)s theo tr\u1ea1m).", "This figure is for station %(tram)s (machine %(may)s belongs to this station; MES records %(chi_so)s by station).", "\uc774 \uc218\uce58\ub294 %(tram)s \uc2a4\ud14c\uc774\uc158\uc758 \uc218\uce58\uc785\ub2c8\ub2e4 (\uc124\ube44 %(may)s\ub294 \uc774 \uc2a4\ud14c\uc774\uc158\uc5d0 \uc18d\ud569\ub2c8\ub2e4; MES\ub294 %(chi_so)s\ub97c \uc2a4\ud14c\uc774\uc158\ubcc4\ub85c \uae30\ub85d\ud569\ub2c8\ub2e4)."),
    "may_len_tram_chi_so_san_luong": ("s\u1ea3n l\u01b0\u1ee3ng", "production", "\uc0dd\uc0b0\ub7c9"),
    "may_len_tram_chi_so_loi": ("l\u1ed7i", "defects", "\ubd88\ub7c9"),
    "may_len_tram_chi_so_oee": ("OEE", "OEE", "OEE"),
    "may_khong_tram_cha": ("M\u00e1y %(may)s kh\u00f4ng c\u00f3 tr\u1ea1m cha trong danh m\u1ee5c, n\u00ean kh\u00f4ng c\u00f3 s\u1ed1 theo tr\u1ea1m \u0111\u1ec3 tr\u1ea3.", "Machine %(may)s has no parent station in the catalogue, so there is no station figure to report.", "\uc124\ube44 %(may)s\ub294 \uc0c1\uc704 \uc2a4\ud14c\uc774\uc158\uc774 \uc5c6\uc5b4\uc2b5\ub2c8\ub2e4."),
    "dung_may_theo_muc": ("D\u1eebng m\u00e1y theo %(muc)s %(ten)s.", "Machine downtime by %(muc)s %(ten)s.", "%(muc)s %(ten)s \uae30\uc900 \uc124\ube44 \uc815\uc9c0 \uc2dc\uac04\uc785\ub2c8\ub2e4."),
    "dung_may_muc_cong_doan": ("c\u00f4ng \u0111o\u1ea1n", "process", "\uacf5\uc815"),
    "dung_may_muc_line": ("line", "line", "\ub77c\uc778"),
}
for _k, _v in _NEW_CAU.items():
    ktl._CAU[_k] = _v


def _node(node_type, node_id, code, name, state="RUNNING"):
    return {"node_type": node_type, "node_id": node_id, "code": code, "name": name, "state": state, "aliases": []}


def _edge(src_type, src_id, dst_type, dst_id):
    return {"src_type": src_type, "src_id": src_id, "rel": "chua", "dst_type": dst_type, "dst_id": dst_id}


INDEX = {"factory": "FAC01", "version": "e942-sample", "nodes": [
    _node("line", 1, "L1", "Line 1"),
    _node("process", 10, "P1", "Press process"),
    _node("work_station", 100, "WS-STAMP-07", "STAMP 07"),
    _node("work_station", 101, "WS-OTHER", "OTHER STATION"),
    _node("equipment_id", 200, "EQ-1", "Stamping machine 1"),
    _node("equipment_id", 201, "EQ-2", "Stamping machine 2"),
], "edges": [
    _edge("line", 1, "process", 10),
    _edge("process", 10, "work_station", 100),
    _edge("process", 10, "work_station", 101),
    _edge("work_station", 100, "equipment_id", 200),
    _edge("work_station", 100, "equipment_id", 201),
]}


# (d) A machine with no parent station: EQ-9 hangs off the process,
# not off any station.
INDEX_NO_PARENT = {"factory": "FAC01", "version": "e959-no-parent", "nodes": INDEX["nodes"] + [
    _node("equipment_id", 209, "EQ-9", "Lone machine 9"),
], "edges": INDEX["edges"] + [
    _edge("process", 10, "equipment_id", 209),
]}


# (c) A third station machine EQ-3 that never stopped: its planned time
# must still be in the station OEE total (E942 b4 numbers).
INDEX_B4 = {"factory": "FAC01", "version": "e942-sample-b4", "nodes": INDEX["nodes"] + [
    _node("equipment_id", 202, "EQ-3", "Stamping machine 3"),
], "edges": INDEX["edges"] + [
    _edge("work_station", 100, "equipment_id", 202),
]}


def _fake_kg_index(index):
    async def _load(factory, node_types=None, **kw):
        return index
    return _load


async def _fake_catalog(factory, query, types):
    return {"found": False, "available": True}


def _prod_row(ws, qty, po="PO1"):
    row = {"factoryCode": "FAC01", "lineCode": "L1", "process": "PRESS", "finalYn": "Y",
           "reflect": "Y", "prodOrderNo": po, "modelCode": "M1", "tactTime": 60.0,
           "serialQty": float(qty), "productionTime": "2026-10-21T01:00:00.000Z",
           "actualDate": "2026-10-21"}
    if ws is not None:
        row["workstation"] = ws
    return row


PROD_ROWS = [_prod_row("STAMP 07", 10), _prod_row("STAMP 07", 20), _prod_row("OTHER STATION", 100)]
PROD_ROWS_NO_WS = [_prod_row(None, 10), _prod_row(None, 20), _prod_row(None, 100)]


class _Resp:
    def __init__(self, payload):
        self.status_code = 200
        self.text = json.dumps(payload)
        self._payload = payload

    def json(self):
        return self._payload


def _install_stubs(gateway_rows, index=INDEX):
    calls = []

    async def _request(method, url, params=None, json_body=None, headers=None, timeout=None, verify=None, retries=None, **kw):
        calls.append((method, url))
        return _Resp(list(gateway_rows))

    saved = (dw_reader.kg_index, dw_reader.catalog_fallback, mes_gateway.request, auth_plan.token_nguoi_hoi)
    dw_reader.kg_index = _fake_kg_index(index)
    dw_reader.catalog_fallback = _fake_catalog
    mes_gateway.request = _request
    auth_plan.token_nguoi_hoi = lambda: "tok-e959"
    return calls, saved


def _restore_stubs(saved):
    (dw_reader.kg_index, dw_reader.catalog_fallback, mes_gateway.request, auth_plan.token_nguoi_hoi) = saved


def _notes_text(lang):
    return "\n".join(data_notes.warnings(lang == "vi", False, lang=lang))


def _first_note(lang):
    txt = _notes_text(lang)
    return txt.split("\n")[0] if txt else ""


def _prod_plan(equipment, locale="vi"):
    plan = {"adapter": "mes", "template_id": "prod.result.actual.daily",
            "endpoint": "/production-result/details/search", "method": "GET",
            "action": "statistic", "entity": "production",
            "filters": {"factoryCode": "TMS", "from": "2026-10-21", "to": "2026-10-21"},
            "fixed_params": {"displayType": "actual"},
            "query_params": {"from": "from", "to": "to", "finalYn": "finalYn", "reflect": "reflect", "state": "state"},
            "locale": locale}
    if equipment is not None:
        plan["args"] = {"equipment": equipment}
    return plan


def _defect_row(ws_code, qty):
    return {"processDefect": {"workStation": {"code": ws_code, "process": {"line": {"code": "L1"}}},
                               "defectDate": "2026-10-21", "defectQty": float(qty)}}


DEFECT_ROWS = [_defect_row("WS-STAMP-07", 12), _defect_row("WS-OTHER", 5)]


def _defect_plan(equipment, locale="vi"):
    plan = {"adapter": "mes", "template_id": "quality.process_defect.raw",
            "endpoint": "/process-defect/search-v2", "method": "GET",
            "action": "statistic", "entity": "defect",
            "filters": {"factoryCode": "TMS", "from": "2026-10-21", "to": "2026-10-21"},
            "measure": {"var": "defect_count", "op": "sum", "field": ["processDefect.defectQty", "defectQty", "qty"]},
            "locale": locale}
    if equipment is not None:
        plan["args"] = {"equipment": equipment}
    return plan


def _defect_total(rows):
    return sum(float((r.get("processDefect") or {}).get("defectQty") or 0) for r in rows)



def _oee_fetch_factory(with_ws=True, variant=None):
    calls = []

    async def _fetch(factory, path, params, token=None, *a, **k):
        calls.append((factory, path))
        if "/work-calendar/search" in path:
            items = [{"process": {"code": "P1", "line": {"code": "L1"}}, "shift": {"name": "SHIFT 1"}, "workDate": "2026-10-21", "workTime": 480}]
            out = _Rows([{"workCalendarSummaryItem": items}])
        elif "/production/search-v2" in path:
            out = _Rows([{"lossTime": 14400, "workStation": {"process": {"code": "P1", "line": {"code": "L1"}}}, "lossDate": "2026-10-21", "shift": {"name": "SHIFT 1"}, "lossCause": {"productivity": "N", "lossMaster": {"classification": {"name": "X"}, "lossCls": {"name": "Y"}}}, "reason": "r"}])
        elif "/loss-time/machine/search-v2" in path:
            out = _Rows([
                {"lossTime": 3600, "equipmentID": {"code": "EQ-1", "name": "Stamping machine 1"}, "lossDate": "2026-10-21", "shift": {"name": "SHIFT 1"}},
                {"lossTime": 10800, "equipmentID": {"code": "EQ-2", "name": "Stamping machine 2"}, "lossDate": "2026-10-21", "shift": {"name": "SHIFT 1"}}])
        elif "/equipment-id/search-v2" in path:
            out = _Rows([
                {"code": "EQ-1", "name": "Stamping machine 1", "equipmentLine": {"code": "L1"}, "equipmentProcess": {"code": "P1"}},
                {"code": "EQ-2", "name": "Stamping machine 2", "equipmentLine": {"code": "L1"}, "equipmentProcess": {"code": "P1"}}])
        elif "/productionOrder/search" in path:
            out = _Rows([{"planQty": 100, "planDate": "2026-10-21", "line": {"code": "L1"}, "prodOrderNo": "PO1", "tactTime": 60.0}])
        elif "/process-defect/search-v2" in path:
            out = _Rows([
                {"processDefect": {"workStation": {"code": "WS-STAMP-07", "process": {"line": {"code": "L1"}}}, "defectDate": "2026-10-21", "defectQty": 2}},
                {"processDefect": {"workStation": {"code": "WS-OTHER", "process": {"line": {"code": "L1"}}}, "defectDate": "2026-10-21", "defectQty": 5}}])
        elif "/production-result/details/search" in path:
            rows = []
            for ws, qty in (("STAMP 07", 10.0), ("STAMP 07", 20.0), ("OTHER STATION", 100.0)):
                r = {"finalYn": "Y", "cancelReason": None, "cancelDetail": None, "actualDate": "2026-10-21", "serialQty": qty, "prodOrderNo": "PO1", "tactTime": 60.0, "lineCode": "L1"}
                if with_ws:
                    r["workstation"] = ws
                rows.append(r)
            out = _Rows(rows)
        else:
            out = _Rows([])
        out.truncated = 0
        return out
    return calls, _fetch


def _oee_plan(equipment, locale="vi"):
    plan = {"adapter": "oee", "fixed_params": {"view": "oee"},
            "filters": {"factoryCode": "TMS", "from": "2026-10-21", "to": "2026-10-21"},
            "locale": locale}
    if equipment is not None:
        plan["args"] = {"equipment": equipment}
    return plan


def _install_oee(with_ws=True, variant=None, index=INDEX):
    calls, fetch = _oee_fetch_factory(with_ws, variant)
    svc = get_oee_service()
    saved = (svc._fetch_all, dw_reader.kg_index, dw_reader.catalog_fallback, auth_plan.token_nguoi_hoi)
    svc._fetch_all = fetch
    dw_reader.kg_index = _fake_kg_index(index)
    dw_reader.catalog_fallback = _fake_catalog
    auth_plan.token_nguoi_hoi = lambda: "tok-e959"
    return calls, svc, saved


def _restore_oee(svc, saved):
    (svc._fetch_all, dw_reader.kg_index, dw_reader.catalog_fallback, auth_plan.token_nguoi_hoi) = saved


DW_LOSS = {"cal_proc": {("P1", "2026-10-21", "SHIFT 1"): 480.0}, "proc_line": {"P1": "L1"},
           "line_loss": [], "mc_loss": [
               {"equipment": "EQ-1", "equipment_name": "Stamping machine 1", "line": "L1", "process": "P1", "shift": "SHIFT 1", "date": "2026-10-21", "minutes": 60.0, "count": 1},
               {"equipment": "EQ-2", "equipment_name": "Stamping machine 2", "line": "L1", "process": "P1", "shift": "SHIFT 1", "date": "2026-10-21", "minutes": 180.0, "count": 1}],
           "po": [], "defects": [], "scans": []}


def _loss_plan(kind, name, locale="vi"):
    plan = {"adapter": "oee", "fixed_params": {"view": "loss_machine"},
            "filters": {"factoryCode": "TMS", "from": "2026-10-21", "to": "2026-10-21"},
            "locale": locale, "group_by": ["equipment"],
            "khung": {"doi_tuong": [{"loai": kind, "nguyen_van": name}]}}
    return plan



def _case_a_production():
    for lang, metric in (("vi", "s\u1ea3n l\u01b0\u1ee3ng"), ("en", "production"), ("ko", "\uc0dd\uc0b0\ub7c9")):
        data_notes.begin()
        _, saved = _install_stubs(PROD_ROWS)
        try:
            rows = run(ApiDataAdapter().execute(_prod_plan("EQ-1", lang)))
        finally:
            _restore_stubs(saved)
        total = sum(float(r.get("serialQty") or 0) for r in rows)
        check("a prod %s: station total 30" % lang, total == 30.0, total)
        check("a prod %s: 2 station rows" % lang, len(rows) == 2, len(rows))
        first = _first_note(lang)
        check("a prod %s: first note names station+machine+metric" % lang,
              "STAMP 07" in first and "EQ-1" in first and metric in first, first)
    # No workstation dimension on the rows: no station figure exists, so
    # the whole-line total stands and no machine->station note is claimed.
    data_notes.begin()
    _, saved = _install_stubs(PROD_ROWS_NO_WS)
    try:
        rows = run(ApiDataAdapter().execute(_prod_plan("EQ-1", "vi")))
    finally:
        _restore_stubs(saved)
    total = sum(float(r.get("serialQty") or 0) for r in rows)
    check("a prod no-ws: line total 130, no station claim", total == 130.0 and "STAMP 07" not in _notes_text("vi"), (total, _notes_text("vi")))


def _case_b_defects():
    for lang, metric in (("vi", "l\u1ed7i"), ("en", "defects"), ("ko", "\ubd88\ub7c9")):
        data_notes.begin()
        _, saved = _install_stubs(DEFECT_ROWS)
        try:
            rows = run(ApiDataAdapter().execute(_defect_plan("EQ-1", lang)))
        finally:
            _restore_stubs(saved)
        check("b defect %s: station total 12" % lang, _defect_total(rows) == 12.0, _defect_total(rows))
        first = _first_note(lang)
        check("b defect %s: first note names station+machine+metric" % lang,
              "STAMP 07" in first and "EQ-1" in first and metric in first, first)
    # Warehouse path: the same station total with the same label.
    data_notes.begin()
    recs = defect_recs_from_station_rows([{"date": "2026-10-21", "workstation_code": "WS-STAMP-07", "process_code": "P1", "line_code": "L1", "qty": 12.0}])
    check("b defect dw: recs total 12", sum(float(r.get("defectQty") or 0) for r in recs) == 12.0, recs)


def _case_d_no_parent():
    # (d1) A machine in the catalogue but with no parent station: no
    # figures at all, and a clear no-parent sentence in the first note.
    for lang in ("vi", "en", "ko"):
        data_notes.begin()
        _, saved = _install_stubs(PROD_ROWS, INDEX_NO_PARENT)
        try:
            rows = run(ApiDataAdapter().execute(_prod_plan("EQ-9", lang)))
        finally:
            _restore_stubs(saved)
        check("d prod no-parent %s: empty, no line total" % lang, rows == [], rows)
        first = _first_note(lang)
        check("d prod no-parent %s: first note names EQ-9, no station figure" % lang,
              "EQ-9" in first and "130" not in _notes_text(lang), first)
        data_notes.begin()
        _, saved = _install_stubs(DEFECT_ROWS, INDEX_NO_PARENT)
        try:
            rows = run(ApiDataAdapter().execute(_defect_plan("EQ-9", lang)))
        finally:
            _restore_stubs(saved)
        check("d defect no-parent %s: empty, no line total" % lang, rows == [], rows)
        data_notes.begin()
        _, svc, saved = _install_oee(index=INDEX_NO_PARENT)
        try:
            rows = run(svc.execute(_oee_plan("EQ-9", lang)))
        finally:
            _restore_oee(svc, saved)
        check("d oee no-parent %s: empty, no line ratios" % lang, rows == [], rows)
    # (d2) A machine name that is not in the catalogue at all: the old M9
    # clarify sentence (kg_not_in_catalog), still no line figures.
    data_notes.begin()
    _, saved = _install_stubs(PROD_ROWS)
    try:
        rows = run(ApiDataAdapter().execute(_prod_plan("EQ-GHOST", "vi")))
    finally:
        _restore_stubs(saved)
    check("d prod unknown machine: empty, M9 note", rows == [] and "ch\u01b0a c\u00f3 trong danh m\u1ee5c" in _notes_text("vi"), (rows, _notes_text("vi")))



def _case_c_oee():
    for lang, metric in (("vi", "OEE"), ("en", "OEE"), ("ko", "OEE")):
        data_notes.begin()
        _, svc, saved = _install_oee()
        try:
            rows = run(svc.execute(_oee_plan("EQ-1", lang)))
        finally:
            _restore_oee(svc, saved)
        agg = [r for r in rows if "oee_pct" in r]
        detail = [r for r in rows if r.get("equipment")]
        check("c oee %s: one aggregate row" % lang, len(agg) == 1, rows)
        if agg:
            a = agg[0]
            check("c oee %s: station ratios OEE 2.92 OA 75.0" % lang,
                  a.get("oee_pct") == 2.92 and a.get("oa_pct") == 75.0 and a.get("op_pct") == 4.17 and a.get("oq_pct") == 93.33
                  and a.get("actual_qty") == 30.0 and a.get("defect_count") == 2.0
                  and a.get("station") == "STAMP 07" and a.get("workstation_code") == "WS-STAMP-07", a)
        check("c oee %s: exactly one detail row, EQ-1 60" % lang,
              len(detail) == 1 and detail[0].get("equipment") == "EQ-1" and detail[0].get("loss_minutes") == 60.0, detail)
        first = _first_note(lang)
        check("c oee %s: first note names station+machine+OEE" % lang,
              "STAMP 07" in first and "EQ-1" in first and "OEE" in first, first)
    # B4: a third station machine that never stopped still adds planned
    # time to the station total (1440 planned, OA 83.33, OEE 1.94), while
    # the detail still shows only the asked machine.
    data_notes.begin()
    _, svc, saved = _install_oee(index=INDEX_B4)
    try:
        rows = run(svc.execute(_oee_plan("EQ-1", "vi")))
    finally:
        _restore_oee(svc, saved)
    agg = [r for r in rows if "oee_pct" in r]
    detail = [r for r in rows if r.get("equipment")]
    check("c oee b4: station total with idle EQ-3 (OEE 1.94 OA 83.33)",
          len(agg) == 1 and agg[0].get("oee_pct") == 1.94 and agg[0].get("oa_pct") == 83.33
          and agg[0].get("work_minutes") == 1440.0 and agg[0].get("loss_minutes") == 240.0, agg)
    check("c oee b4: detail still only EQ-1", len(detail) == 1 and detail[0].get("equipment") == "EQ-1", detail)


def _case_e_downtime_level():
    async def _fake_load_dw(*a, **k):
        return dict(DW_LOSS)
    for lang, kind, name, muc in (("vi", "cong_doan", "Press process", "c\u00f4ng \u0111o\u1ea1n"),
                                  ("en", "cong_doan", "Press process", "process"),
                                  ("ko", "cong_doan", "Press process", "\uacf5\uc815"),
                                  ("vi", "line", "Line 1", "line")):
        data_notes.begin()
        _, svc, saved = _install_oee()
        old = svc._load_dw
        svc._load_dw = _fake_load_dw
        try:
            rows = run(svc.execute(_loss_plan(kind, name, lang)))
        finally:
            svc._load_dw = old
            _restore_oee(svc, saved)
        total = sum(float(r.get("loss_minutes") or 0) for r in rows)
        check("e downtime %s %s: table 240 as base" % (lang, kind), total == 240.0 and len(rows) == 2, rows)
        first = _first_note(lang)
        check("e downtime %s %s: first note names level+name" % (lang, kind),
              muc in first and name in first, first)


def _case_f_unchanged():
    # Station / line / model / factory questions keep base behaviour:
    # no machine->station note, and the figures are the base ones.
    data_notes.begin()
    _, saved = _install_stubs(PROD_ROWS)
    try:
        rows = run(ApiDataAdapter().execute(_prod_plan(None, "vi")))
    finally:
        _restore_stubs(saved)
    check("f prod line: 130, no machine note", sum(float(r.get("serialQty") or 0) for r in rows) == 130.0 and "m\u00e1y" not in _notes_text("vi"), (rows, _notes_text("vi")))
    data_notes.begin()
    _, saved = _install_stubs(DEFECT_ROWS)
    try:
        rows = run(ApiDataAdapter().execute(_defect_plan(None, "vi")))
    finally:
        _restore_stubs(saved)
    check("f defect line: 17, no machine note", _defect_total(rows) == 17.0 and "m\u00e1y" not in _notes_text("vi"), (rows, _notes_text("vi")))
    data_notes.begin()
    _, svc, saved = _install_oee()
    try:
        rows = run(svc.execute(_oee_plan(None, "vi")))
    finally:
        _restore_oee(svc, saved)
    agg = [r for r in rows if "oee_pct" in r]
    check("f oee line: ratios 25.62/50.0, no machine note",
          len(agg) == 1 and agg[0].get("oee_pct") == 25.62 and agg[0].get("oa_pct") == 50.0 and "m\u00e1y" not in _notes_text("vi"), (agg, _notes_text("vi")))


def _chat_text(lang, chinh, khung_label, extra_truoc=()):
    """Assemble chat_text with ktl.lap the way app.py does (app.py:7379-
    7381 + lap_payload): khung, then truoc_chinh = dau notes + other
    truoc notes, then the main answer, then ghi_chu (canh_bao + ghi_chu).
    No mac_dinh_ky: these turns carry an explicit from/to, so the real
    flow has none either."""
    p = data_notes.warnings_phan(lang == "vi", False, lang=lang)
    khung = ktl.dong_khung(khung_label, "TMS", "2026-10-21", "2026-10-21", lang)
    return ktl.lap(chinh, khung=khung, truoc_chinh=list(p["dau"]) + list(extra_truoc),
                    ghi_chu=list(p["canh_bao"]) + list(p["ghi_chu"]), cuoi=list(p["tuoi"]))


def _first_sentence(chat):
    """First sentence of the answer: the khung line is a header, not a
    sentence (it carries no sentence terminator), so the first sentence
    is the first terminated sentence after it. Empty when the header
    itself ends a sentence, so such a case fails loudly instead of
    passing on a wrong split."""
    head, sep, body = chat.partition("\n\n")
    if not sep or re.search(r"[.!?\u3002]", head):
        return ""
    m = re.search(r"[.!?\u3002]", body)
    return body[:m.end()] if m else body


def _check_first_sentence(tag, lang, target, chat, extra_notes=()):
    notes = data_notes.warnings(lang == "vi", False, lang=lang)
    all_notes = list(notes) + [n for n in extra_notes]
    p = data_notes.warnings_phan(lang == "vi", False, lang=lang)
    expected = next((n for n in p["dau"] if target in n), None)
    first = _first_sentence(chat)
    check(tag + ": first sentence is the target note",
          len(all_notes) >= 2 and expected is not None and first == expected, first)
    others = [n for n in all_notes if target not in n]
    check(tag + ": every other note is present, after the first sentence",
          bool(others) and all(n in chat and n not in first for n in others),
          [n for n in others if n not in chat or n in first])



def _case_v2_first_sentence():
    # Second notes, each a real note of its own path, recorded AFTER the
    # target note (probe output, see XONG.txt): (a)/(c) scope_ca_chua_loc
    # (PR-SCOPE): the plan carries a shift scope in filters["_scope"]["ca"]
    # with the ontology ca_1 API code D001001 (ontology.yaml pham_vi.ca);
    # the adapters cannot filter these figures by shift, so they note it
    # dau=True after the machine->station note. (b) mes_loi_ngay_ghi_nhan
    # (E759): the defect plan carries the cut marker
    # filters["_open_period_cut"] written by _cut_open_actual_period; the
    # note is a plain ghi_chu after the main answer. (e) scope_ca_chua_loc
    # again, with the 12-hour ca_1_12h code D001004 (no distinct MES shift
    # name, oee_service:1802-1803); the V2 fix in oee_service records the
    # level label BEFORE it. (d) the no-parent adapter turn records only
    # its own note, so the second note is the shift-frame note app.py
    # appends to truoc_chinh for the same shift-scoped turn (ktl
    # shift_frame_note, SHIFT 1 on 21/10/2026); in the real assembly dau
    # notes precede it (app.py:7379).
    _CA = "D001001"
    _CA12 = "D001004"
    # (a) production, vi/en/ko.
    for lang, metric_key, chinh in (
            ("vi", "may_len_tram_chi_so_san_luong",
             "S\u1ea3n l\u01b0\u1ee3ng ng\u00e0y 21/10/2026: 30."),
            ("en", "may_len_tram_chi_so_san_luong", "Production on 21/10/2026: 30."),
            ("ko", "may_len_tram_chi_so_san_luong", "2026-10-21 \uc0dd\uc0b0\ub7c9: 30.")):
        data_notes.begin()
        plan = _prod_plan("EQ-1", lang)
        plan["filters"]["_scope"] = {"ca": _CA}
        _, saved = _install_stubs(PROD_ROWS)
        try:
            rows = run(ApiDataAdapter().execute(plan))
        finally:
            _restore_stubs(saved)
        if lang == "vi":
            check("v2 a prod: station total 30 with shift scope",
                  sum(float(r.get("serialQty") or 0) for r in rows) == 30.0, rows)
        target = ktl.cau("may_len_tram", lang, tram="STAMP 07", may="EQ-1",
                         chi_so=ktl.cau(metric_key, lang))
        chat = _chat_text(lang, chinh, ktl.frame_label("production", lang))
        _check_first_sentence("v2 a prod %s" % lang, lang, target, chat)
    # (b) defects, vi/en/ko.
    for lang, metric_key, chinh in (
            ("vi", "may_len_tram_chi_so_loi", "S\u1ed1 l\u1ed7i ng\u00e0y 21/10/2026: 12."),
            ("en", "may_len_tram_chi_so_loi", "Defects on 21/10/2026: 12."),
            ("ko", "may_len_tram_chi_so_loi", "2026-10-21 \ubd88\ub7c9: 12.")):
        data_notes.begin()
        plan = _defect_plan("EQ-1", lang)
        plan["filters"]["_open_period_cut"] = {"to_after": "2026-10-21"}
        _, saved = _install_stubs(DEFECT_ROWS)
        try:
            rows = run(ApiDataAdapter().execute(plan))
        finally:
            _restore_stubs(saved)
        if lang == "vi":
            check("v2 b defect: station total 12 with record-date note",
                  _defect_total(rows) == 12.0, rows)
        target = ktl.cau("may_len_tram", lang, tram="STAMP 07", may="EQ-1",
                         chi_so=ktl.cau(metric_key, lang))
        chat = _chat_text(lang, chinh, ktl.frame_label("defect", lang))
        _check_first_sentence("v2 b defect %s" % lang, lang, target, chat)



    # (c) OEE, vi/en/ko.
    for lang, metric_key, chinh in (
            ("vi", "may_len_tram_chi_so_oee", "OEE ng\u00e0y 21/10/2026: 2,92%."),
            ("en", "may_len_tram_chi_so_oee", "OEE on 21/10/2026: 2.92%."),
            ("ko", "may_len_tram_chi_so_oee", "2026-10-21 OEE: 2.92%.")):
        data_notes.begin()
        plan = _oee_plan("EQ-1", lang)
        plan["filters"]["_scope"] = {"ca": _CA}
        _, svc, saved = _install_oee()
        try:
            rows = run(svc.execute(plan))
        finally:
            _restore_oee(svc, saved)
        if lang == "vi":
            agg = [r for r in rows if "oee_pct" in r]
            check("v2 c oee: station ratios 2.92/75.0 with shift scope",
                  len(agg) == 1 and agg[0].get("oee_pct") == 2.92 and agg[0].get("oa_pct") == 75.0, agg)
        target = ktl.cau("may_len_tram", lang, tram="STAMP 07", may="EQ-1",
                         chi_so=ktl.cau(metric_key, lang))
        chat = _chat_text(lang, chinh, ktl.frame_label("oee", lang))
        _check_first_sentence("v2 c oee %s" % lang, lang, target, chat)
    # (d) machine with no parent station, vi/en/ko: the answer has no
    # figures, so the main answer is empty and chat_text is khung +
    # truoc_chinh only.
    for lang in ("vi", "en", "ko"):
        data_notes.begin()
        plan = _prod_plan("EQ-9", lang)
        plan["filters"]["_scope"] = {"ca": _CA}
        _, saved = _install_stubs(PROD_ROWS, INDEX_NO_PARENT)
        try:
            rows = run(ApiDataAdapter().execute(plan))
        finally:
            _restore_stubs(saved)
        if lang == "vi":
            check("v2 d no-parent: empty, no line total", rows == [], rows)
        extra = [ktl.cau("shift_frame_note", lang, shift="SHIFT 1",
                         start="06:00 21/10/2026", end="14:00 21/10/2026", work="21/10/2026")]
        target = ktl.cau("may_khong_tram_cha", lang, may="EQ-9")
        chat = _chat_text(lang, "", ktl.frame_label("production", lang), extra_truoc=extra)
        _check_first_sentence("v2 d no-parent %s" % lang, lang, target, chat, extra_notes=extra)



    # (e) loss_machine level label, vi/en/ko cong_doan + vi line.
    for lang, kind, name, kind_key, chinh in (
            ("vi", "cong_doan", "Press process", "dung_may_muc_cong_doan",
             "T\u1ed5ng th\u1eddi gian d\u1eebng m\u00e1y: 240 ph\u00fat."),
            ("en", "cong_doan", "Press process", "dung_may_muc_cong_doan",
             "Total machine downtime: 240 minutes."),
            ("ko", "cong_doan", "Press process", "dung_may_muc_cong_doan",
             "\ucd1d \uc124\ube44 \uc815\uc9c0 \uc2dc\uac04: 240\ubd84."),
            ("vi", "line", "Line 1", "dung_may_muc_line",
             "T\u1ed5ng th\u1eddi gian d\u1eebng m\u00e1y: 240 ph\u00fat.")):
        async def _fake_load_dw(*a, **k):
            return dict(DW_LOSS)
        data_notes.begin()
        plan = _loss_plan(kind, name, lang)
        plan["filters"]["_scope"] = {"ca": _CA12}
        _, svc, saved = _install_oee()
        old = svc._load_dw
        svc._load_dw = _fake_load_dw
        try:
            rows = run(svc.execute(plan))
        finally:
            svc._load_dw = old
            _restore_oee(svc, saved)
        if lang == "vi" and kind == "cong_doan":
            check("v2 e downtime: table 240 with 12h shift scope",
                  sum(float(r.get("loss_minutes") or 0) for r in rows) == 240.0, rows)
        target = ktl.cau("dung_may_theo_muc", lang, muc=ktl.cau(kind_key, lang), ten=name)
        chat = _chat_text(lang, chinh, ktl.frame_label("loss_time", lang))
        _check_first_sentence("v2 e downtime %s %s" % (lang, kind), lang, target, chat)



def main():
    _case_a_production()
    _case_b_defects()
    _case_c_oee()
    _case_d_no_parent()
    _case_e_downtime_level()
    _case_f_unchanged()
    _case_v2_first_sentence()
    print("Passed: %d/%d" % (COUNT[0] - len(FAILS), COUNT[0]))
    if FAILS:
        print("FAILURES: %s" % ", ".join(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
