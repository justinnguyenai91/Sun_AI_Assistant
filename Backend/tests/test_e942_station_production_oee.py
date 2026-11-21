# -*- coding: utf-8 -*-
"""KHOAN-E942-A1-TRAM-SL-OEE-V1+V2+V3 (GS E942 + E943): production and
the OEE view go through the same station gate as defect/loss
(station_scope.resolve_for_plan), instead of answering a one-station
question with whole-line figures. Expectations come from the brief and
hand computation, not product code: the B08d probe fixture
(Backend/tests/fixtures/mes_production_result_b08d.json) shows every
/production-result/details/search row carries flat string fields
'process' and 'workstation' (fixture lines 23-25); the OEE ratios
below are hand-computed from the fake numbers in this file.
(b) planned 480 + 480 = 960, loss 60 + 180 = 240, actual 30, ideal 30,
defects 2 -> OA 75.0, operating 720, OP 4.17, OQ 93.33, OEE 2.92;
per-machine OA is 87.5 / 62.5. (V1 pinned the wrong OA 50.0 here:
planned time taken once instead of summed per machine.)
(b2) V3: the calendar is the PROCESS calendar (P1: shift 1 = 480,
shift 2 = 240), so EACH machine's planned time is 480 + 240 = 720
— a machine that stopped in shift 1 still counts shift 2. Total
planned 720 + 720 = 1440, loss 240, operating 1200 -> OA 83.33,
OP 30/1200 = 2.5, OQ 93.33, OEE 1.94; per-machine OA 91.67 /
75.0, the original _view_loss_machine(data, ["equipment"]) detail.
(V2 grouped by (equipment, shift) and pinned the wrong 720 / 66.67
and detail 240 / 25.0 for EQ-2.)
(b4) V3: station with 3 machines in scope, EQ-3 never stopped:
planned 3 x 480 = 1440, loss 240, operating 1200 -> OA 83.33,
OP 2.5, OQ 93.33, OEE 1.94; EQ-3 has no detail row (the detail is
the original per-equipment rows) but its 480 is in the total.
(3) V3: a scope with no equipment_codes counts only the machines
that stopped and adds the oee_tram_thieu_may note (vi/en/ko; the
key is proposed for ontology.yaml, S2 adds it at merge — the test
monkeypatches ktl._CAU with the triple).
(b5) V4: station with 3 machines, EQ-3 DELETED with no loss row and
EQ-2 DELETED with a loss row: planned 2 x 480 = 960 (EQ-3 excluded),
loss 240, operating 720 -> OA 75.0, OP 30/720 = 4.17, OQ 93.33,
OEE 2.92; scope equipment_codes is still [EQ-1, EQ-2, EQ-3] but
running_equipment_codes is [EQ-1]. (b4) still holds: a zero-loss
RUNNING machine (EQ-3 there) stays in the total.

No Groq / MES / DB / Redis. Run from Backend:
python3 tests/test_e942_station_production_oee.py
"""
import asyncio
import io
import json
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-e942", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false", "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}), "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1", "EXTERNAL_API_TOKEN": "tok-e942-DichVu", "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://xe942:x@127.0.0.1:1/khong_co"}
os.environ.update(ENV)
for _k in ("HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN"):
    os.environ.pop(_k, None)
logging.disable(logging.CRITICAL)
from app.adapters import auth_plan, data_notes, dw_reader, mes_gateway, station_scope  # noqa: E402
from app.adapters.mes_api_adapter import ApiDataAdapter  # noqa: E402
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


# Fake KG index (made-up names/codes, E54): line L1, process P1, station
# STAMP 07 (WS-STAMP-07) with machines EQ-1 / EQ-2, plus station OTHER
# STATION on the same line, so a station answer must exclude its rows.
# The fixture station is STAMP 07, not PRESS 07: the brief's (a) name
# ST-PRESS-07 token-matches PRESS 07 in the shared resolver
# (kg_station_resolver._text_matches: every token of the station name is
# a token of the query), so with that fixture name (a) would resolve
# instead of going not_found. ST-PRESS-07 is genuinely absent here.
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


async def _fake_kg_index(factory, node_types=None, **kw):
    return INDEX


# (b4) V3: the same station with a third machine EQ-3 that never stopped
# (no loss row anywhere); its planned time must still be in the total.
INDEX_B4 = {"factory": "FAC01", "version": "e942-sample-b4", "nodes": INDEX["nodes"] + [
    _node("equipment_id", 202, "EQ-3", "Stamping machine 3"),
], "edges": INDEX["edges"] + [
    _edge("work_station", 100, "equipment_id", 202),
]}


async def _fake_kg_index_b4(factory, node_types=None, **kw):
    return INDEX_B4


# (b5) V4: the same station, but EQ-2 and EQ-3 are DELETED: EQ-2 stopped
# (it has a loss row, so it still counts), EQ-3 never stopped (its 480
# must NOT be in the total). equipment_codes stays [EQ-1, EQ-2, EQ-3];
# running_equipment_codes is [EQ-1].
INDEX_B5 = {"factory": "FAC01", "version": "e942-sample-b5", "nodes": [
    _node("line", 1, "L1", "Line 1"),
    _node("process", 10, "P1", "Press process"),
    _node("work_station", 100, "WS-STAMP-07", "STAMP 07"),
    _node("work_station", 101, "WS-OTHER", "OTHER STATION"),
    _node("equipment_id", 200, "EQ-1", "Stamping machine 1"),
    _node("equipment_id", 201, "EQ-2", "Stamping machine 2", "DELETED"),
    _node("equipment_id", 202, "EQ-3", "Stamping machine 3", "DELETED"),
], "edges": [
    _edge("line", 1, "process", 10),
    _edge("process", 10, "work_station", 100),
    _edge("process", 10, "work_station", 101),
    _edge("work_station", 100, "equipment_id", 200),
    _edge("work_station", 100, "equipment_id", 201),
    _edge("work_station", 100, "equipment_id", 202),
]}


async def _fake_kg_index_b5(factory, node_types=None, **kw):
    return INDEX_B5



# (3) V3: the station exists in the KG but no machine is listed under it,
# so the resolved scope carries equipment_codes == [].
INDEX_NOEQ = {"factory": "FAC01", "version": "e942-sample-noeq", "nodes": [
    _node("line", 1, "L1", "Line 1"),
    _node("process", 10, "P1", "Press process"),
    _node("work_station", 100, "WS-STAMP-07", "STAMP 07"),
    _node("work_station", 101, "WS-OTHER", "OTHER STATION"),
], "edges": [
    _edge("line", 1, "process", 10),
    _edge("process", 10, "work_station", 100),
    _edge("process", 10, "work_station", 101),
]}


async def _fake_kg_index_noeq(factory, node_types=None, **kw):
    return INDEX_NOEQ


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


def _install_stubs(gateway_rows):
    calls = []

    async def _request(method, url, params=None, json_body=None, headers=None, timeout=None, verify=None, retries=None, **kw):
        calls.append((method, url))
        return _Resp(list(gateway_rows))

    saved = (dw_reader.kg_index, dw_reader.catalog_fallback, mes_gateway.request, auth_plan.token_nguoi_hoi)
    dw_reader.kg_index = _fake_kg_index
    dw_reader.catalog_fallback = _fake_catalog
    mes_gateway.request = _request
    auth_plan.token_nguoi_hoi = lambda: "tok-e942"
    return calls, saved


def _restore_stubs(saved):
    (dw_reader.kg_index, dw_reader.catalog_fallback, mes_gateway.request, auth_plan.token_nguoi_hoi) = saved


def _notes_text(lang):
    return "\n".join(data_notes.warnings(lang == "vi", False, lang=lang))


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


SCOPE_TRAM = {
    "vi": "Chưa lọc được theo trạm cho số này: số trên bảng là số của cả line, không phải của riêng trạm đó.",
    "en": "Could not filter this figure by station: the table shows the whole-line figure, not that station's figure.",
    "ko": "이 수치를 스테이션별로 필터링하지 못했습니다: 표의 수치는 해당 스테이션이 아니라 라인 전체의 수치입니다.",
}


def _case_prod_unknown():
    # (a) Fake station names: kg_not_in_catalog, 0 MES data calls.
    for name in ("ST-PRESS-07", "PK-20"):
        for locale in ("vi", "en", "ko"):
            calls, saved = _install_stubs(PROD_ROWS)
            try:
                data_notes.begin()
                rows = run(ApiDataAdapter().execute(_prod_plan(name, locale)))
                txt = {lg: _notes_text(lg) for lg in ("vi", "en", "ko")}
            finally:
                _restore_stubs(saved)
            check("prod (a) %s %s: 0 rows" % (name, locale), rows == [], rows)
            check("prod (a) %s %s: 0 MES calls" % (name, locale), calls == [], calls)
            for lg in ("vi", "en", "ko"):
                check("prod (a) %s %s: kg_not_in_catalog %s" % (name, locale, lg),
                      ktl.cau("kg_not_in_catalog", lg) in txt[lg], txt[lg][:200])


def _case_prod_station():
    # (b) Real station: only its rows, other-station rows excluded.
    calls, saved = _install_stubs(PROD_ROWS)
    try:
        data_notes.begin()
        rows = run(ApiDataAdapter().execute(_prod_plan("STAMP 07")))
    finally:
        _restore_stubs(saved)
    got = sorted(r.get("serialQty") for r in rows)
    check("prod (b): only station rows", got == [10.0, 20.0], rows)
    check("prod (b): station sum 30", sum(r.get("serialQty") for r in rows) == 30.0, rows)
    check("prod (b): no other-station row", all(r.get("workstation") == "STAMP 07" for r in rows), rows)


def _case_prod_no_ws():
    # (c) Rows without a station field: line figures stay, with the note.
    calls, saved = _install_stubs(PROD_ROWS_NO_WS)
    try:
        data_notes.begin()
        rows = run(ApiDataAdapter().execute(_prod_plan("STAMP 07")))
        txt = {lg: _notes_text(lg) for lg in ("vi", "en", "ko")}
    finally:
        _restore_stubs(saved)
    check("prod (c): rows unfiltered (line figures)", sum(r.get("serialQty") for r in rows) == 130.0, rows)
    for lg in ("vi", "en", "ko"):
        check("prod (c): scope_tram_chua_loc %s" % lg, SCOPE_TRAM[lg] in txt[lg], txt[lg][:200])


def _case_prod_controls():
    # (d) Line question and specific-machine question: whole-line rows.
    for label, equipment in (("line", None), ("machine", "EQ-1")):
        calls, saved = _install_stubs(PROD_ROWS)
        try:
            data_notes.begin()
            rows = run(ApiDataAdapter().execute(_prod_plan(equipment)))
        finally:
            _restore_stubs(saved)
        check("prod (d) %s: whole-line rows" % label, sum(r.get("serialQty") for r in rows) == 130.0, rows)


def _oee_fetch_factory(with_ws=True, variant=None):
    calls = []

    async def _fetch(factory, path, params, token=None, *a, **k):
        calls.append((factory, path))
        if "/work-calendar/search" in path:
            # (b2) variant: the two machines stopped in different shifts
            # whose calendars differ (SHIFT 1: 480, SHIFT 2: 240), so
            # their planned minutes differ although they share process P1.
            items = [{"process": {"code": "P1", "line": {"code": "L1"}}, "shift": {"name": "SHIFT 1"}, "workDate": "2026-10-21", "workTime": 480}]
            if variant == "b2":
                items.append({"process": {"code": "P1", "line": {"code": "L1"}}, "shift": {"name": "SHIFT 2"}, "workDate": "2026-10-21", "workTime": 240})
            out = _Rows([{"workCalendarSummaryItem": items}])
        elif "/production/search-v2" in path:
            out = _Rows([{"lossTime": 14400, "workStation": {"process": {"code": "P1", "line": {"code": "L1"}}}, "lossDate": "2026-10-21", "shift": {"name": "SHIFT 1"}, "lossCause": {"productivity": "N", "lossMaster": {"classification": {"name": "X"}, "lossCls": {"name": "Y"}}}, "reason": "r"}])
        elif "/loss-time/machine/search-v2" in path:
            out = _Rows([
                {"lossTime": 3600, "equipmentID": {"code": "EQ-1", "name": "Stamping machine 1"}, "lossDate": "2026-10-21", "shift": {"name": "SHIFT 1"}},
                {"lossTime": 10800, "equipmentID": {"code": "EQ-2", "name": "Stamping machine 2"}, "lossDate": "2026-10-21", "shift": {"name": "SHIFT 2" if variant == "b2" else "SHIFT 1"}}])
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


def _install_oee(with_ws=True, variant=None):
    calls, fetch = _oee_fetch_factory(with_ws, variant)
    svc = get_oee_service()
    saved = (svc._fetch_all, dw_reader.kg_index, dw_reader.catalog_fallback, auth_plan.token_nguoi_hoi)
    svc._fetch_all = fetch
    dw_reader.kg_index = {"b4": _fake_kg_index_b4, "b5": _fake_kg_index_b5, "noeq": _fake_kg_index_noeq}.get(variant, _fake_kg_index)
    dw_reader.catalog_fallback = _fake_catalog
    auth_plan.token_nguoi_hoi = lambda: "tok-e942"
    return calls, svc, saved


def _restore_oee(svc, saved):
    (svc._fetch_all, dw_reader.kg_index, dw_reader.catalog_fallback, auth_plan.token_nguoi_hoi) = saved


def _case_oee_unknown():
    # (a) Fake station names: kg_not_in_catalog, 0 MES data calls.
    for name in ("ST-PRESS-07", "PK-20"):
        calls, svc, saved = _install_oee()
        try:
            data_notes.begin()
            rows = run(svc.execute(_oee_plan(name)))
            txt = {lg: _notes_text(lg) for lg in ("vi", "en", "ko")}
        finally:
            _restore_oee(svc, saved)
        check("oee (a) %s: 0 rows" % name, rows == [], rows)
        check("oee (a) %s: 0 MES calls" % name, calls == [], calls)
        for lg in ("vi", "en", "ko"):
            check("oee (a) %s: kg_not_in_catalog %s" % (name, lg), ktl.cau("kg_not_in_catalog", lg) in txt[lg], txt[lg][:200])


def _case_oee_station():
    # (b) V2 hand-computed aggregate: planned 480 + 480 = 960, loss
    # 60 + 180 = 240, actual 30, ideal 30, defects 2 -> OA 75.0
    # (= 1 - 240/960), operating 720, OP 30/720 = 4.17, OQ 93.33,
    # OEE 2.92. Per-machine OA is 87.5 / 62.5: the aggregate OA lies
    # between them. (V1 pinned the wrong OA 50.0 here: planned time
    # taken once instead of summed per machine.)
    for locale in ("vi", "en", "ko"):
        calls, svc, saved = _install_oee()
        try:
            data_notes.begin()
            rows = run(svc.execute(_oee_plan("STAMP 07", locale)))
        finally:
            _restore_oee(svc, saved)
        agg = [r for r in rows if "oee_pct" in r]
        det = {r.get("equipment"): r for r in rows if r.get("equipment")}
        check("oee (b) %s: one aggregate row" % locale, len(agg) == 1, rows)
        if len(agg) == 1:
            a = agg[0]
            check("oee (b) %s: station figures" % locale,
                  (a.get("line"), a.get("work_minutes"), a.get("loss_minutes"), a.get("operating_minutes"), a.get("actual_qty"), a.get("ideal_minutes"), a.get("defect_count")) == ("L1", 960.0, 240.0, 720.0, 30.0, 30.0, 2.0), a)
            check("oee (b) %s: ratios from summed components" % locale,
                  (a.get("oa_pct"), a.get("op_pct"), a.get("oq_pct"), a.get("oee_pct")) == (75.0, 4.17, 93.33, 2.92), a)
            check("oee (b) %s: aggregate OA between the machines" % locale,
                  62.5 <= a.get("oa_pct") <= 87.5, a)
            check("oee (b3) %s: aggregate names the station" % locale,
                  (a.get("station"), a.get("workstation_code")) == ("STAMP 07", "WS-STAMP-07"), a)
        if locale == "vi":
            check("oee (b): per-machine detail EQ-1", det.get("EQ-1", {}).get("availability_pct") == 87.5 and det.get("EQ-1", {}).get("loss_minutes") == 60.0, det.get("EQ-1"))
            check("oee (b): per-machine detail EQ-2", det.get("EQ-2", {}).get("availability_pct") == 62.5 and det.get("EQ-2", {}).get("loss_minutes") == 180.0, det.get("EQ-2"))


def _case_oee_station_b2():
    # (b2) V3: EQ-1 stopped in SHIFT 1 and EQ-2 in SHIFT 2, same process
    # P1 and station. The calendar is the PROCESS calendar (shift 1 =
    # 480, shift 2 = 240), so EACH machine's planned time is 480 + 240
    # = 720 — a machine that stopped in one shift still counts the
    # other shift's calendar. Hand-computed: planned 720 + 720 = 1440,
    # loss 60 + 180 = 240, operating 1200, OA 83.33 (= 1200/1440),
    # OP 30/1200 = 2.5, OQ 93.33, OEE 1.94. Per-machine OA is 91.67 /
    # 75.0 (the original _view_loss_machine(data, ["equipment"])
    # detail); the plain average (91.67 + 75.0) / 2 = 83.33 happens to
    # equal the aggregate here because both machines share one process
    # calendar, so the check below pins the summed components instead.
    # (V2 pinned the wrong 720 / 66.67 and detail 240 / 25.0.)
    calls, svc, saved = _install_oee(variant="b2")
    try:
        data_notes.begin()
        rows = run(svc.execute(_oee_plan("STAMP 07")))
    finally:
        _restore_oee(svc, saved)
    agg = [r for r in rows if "oee_pct" in r]
    det = {r.get("equipment"): r for r in rows if r.get("equipment")}
    check("oee (b2): one aggregate row", len(agg) == 1, rows)
    if len(agg) == 1:
        a = agg[0]
        check("oee (b2): station figures",
              (a.get("work_minutes"), a.get("loss_minutes"), a.get("operating_minutes")) == (1440.0, 240.0, 1200.0), a)
        check("oee (b2): ratios from summed components",
              (a.get("oa_pct"), a.get("op_pct"), a.get("oq_pct"), a.get("oee_pct")) == (83.33, 2.5, 93.33, 1.94), a)
        check("oee (b2): aggregate names the station",
              (a.get("station"), a.get("workstation_code")) == ("STAMP 07", "WS-STAMP-07"), a)
    check("oee (b2): per-machine detail EQ-1",
          (det.get("EQ-1", {}).get("work_minutes"), det.get("EQ-1", {}).get("availability_pct")) == (720.0, 91.67), det.get("EQ-1"))
    check("oee (b2): per-machine detail EQ-2",
          (det.get("EQ-2", {}).get("work_minutes"), det.get("EQ-2", {}).get("availability_pct")) == (720.0, 75.0), det.get("EQ-2"))



def _case_oee_station_b4():
    # (b4) V3: station with 3 machines in scope, EQ-3 never stopped.
    # Calendar (b): one shift, 480 per machine. Hand-computed: planned
    # 3 x 480 = 1440, loss 60 + 180 + 0 = 240, operating 1200,
    # OA 83.33 (= 1200/1440), OP 30/1200 = 2.5, OQ 93.33, OEE 1.94.
    # The 1440 (not 960 = the two detail rows' planned time) proves
    # EQ-3's 480 is in the total although EQ-3 has no detail row: the
    # detail is the original per-equipment _view_loss_machine rows.
    calls, svc, saved = _install_oee(variant="b4")
    try:
        data_notes.begin()
        rows = run(svc.execute(_oee_plan("STAMP 07")))
    finally:
        _restore_oee(svc, saved)
    agg = [r for r in rows if "oee_pct" in r]
    det = {r.get("equipment"): r for r in rows if r.get("equipment")}
    check("oee (b4): one aggregate row", len(agg) == 1, rows)
    if len(agg) == 1:
        a = agg[0]
        check("oee (b4): station figures",
              (a.get("work_minutes"), a.get("loss_minutes"), a.get("operating_minutes")) == (1440.0, 240.0, 1200.0), a)
        check("oee (b4): ratios from summed components",
              (a.get("oa_pct"), a.get("op_pct"), a.get("oq_pct"), a.get("oee_pct")) == (83.33, 2.5, 93.33, 1.94), a)
        check("oee (b4): aggregate names the station",
              (a.get("station"), a.get("workstation_code")) == ("STAMP 07", "WS-STAMP-07"), a)
    check("oee (b4): per-machine detail EQ-1",
          (det.get("EQ-1", {}).get("work_minutes"), det.get("EQ-1", {}).get("availability_pct")) == (480.0, 87.5), det.get("EQ-1"))
    check("oee (b4): per-machine detail EQ-2",
          (det.get("EQ-2", {}).get("work_minutes"), det.get("EQ-2", {}).get("availability_pct")) == (480.0, 62.5), det.get("EQ-2"))
    check("oee (b4): zero-loss machine has no detail row", "EQ-3" not in det, det)
def _case_station_scope_running():
    # V4: the scope carries running_equipment_codes, equipment_codes is
    # unchanged (every linked machine, whatever its state).
    scope = run(station_scope.resolve_scope("TMS", "STAMP 07", True, index=INDEX))
    check("scope (V4): base equipment_codes unchanged",
          sorted(scope.get("equipment_codes") or []) == ["EQ-1", "EQ-2"], scope)
    check("scope (V4): base running_equipment_codes",
          sorted(scope.get("running_equipment_codes") or []) == ["EQ-1", "EQ-2"], scope)
    scope_b5 = run(station_scope.resolve_scope("TMS", "STAMP 07", True, index=INDEX_B5))
    check("scope (b5): equipment_codes keeps DELETED machines",
          sorted(scope_b5.get("equipment_codes") or []) == ["EQ-1", "EQ-2", "EQ-3"], scope_b5)
    check("scope (b5): running_equipment_codes only RUNNING",
          scope_b5.get("running_equipment_codes") == ["EQ-1"], scope_b5)
    # Catalog fallback: the API answer carries no state, so the machine
    # counts as RUNNING; when it does carry a state, that state decides.
    # "PK-20" is not in the KG (case (a) proves it reaches the fallback).
    saved = dw_reader.catalog_fallback

    async def _found_no_state(factory, query, types):
        return {"found": True, "available": True, "code": query, "name": "Machine " + query, "node_type": "equipment_id"}

    async def _found_deleted(factory, query, types):
        return {"found": True, "available": True, "code": query, "name": "Machine " + query, "node_type": "equipment_id", "state": "DELETED"}

    try:
        dw_reader.catalog_fallback = _found_no_state
        scope_fb = run(station_scope.resolve_scope("TMS", "PK-20", True, index=INDEX))
        check("scope (V4 fallback): no state counts as RUNNING",
              scope_fb.get("equipment_codes") == ["PK-20"] and scope_fb.get("running_equipment_codes") == ["PK-20"], scope_fb)
        dw_reader.catalog_fallback = _found_deleted
        scope_del = run(station_scope.resolve_scope("TMS", "PK-20", True, index=INDEX))
        check("scope (V4 fallback): DELETED state is filtered",
              scope_del.get("equipment_codes") == ["PK-20"] and scope_del.get("running_equipment_codes") == [], scope_del)
    finally:
        dw_reader.catalog_fallback = saved


def _case_oee_station_b5():
    # (b5) V4: EQ-3 DELETED with no loss row must NOT add planned time;
    # EQ-2 DELETED with a loss row still counts. Hand-computed, one shift
    # of 480 per machine: planned 480 + 480 = 960, loss 60 + 180 = 240,
    # operating 720, OA 75.0 (= 720/960), OP 30/720 = 4.17, OQ 93.33,
    # OEE 2.92. Per-machine OA is 87.5 / 62.5; the 960 (not 1440 as in
    # (b4), not 480) proves EQ-3 is out and EQ-2 is in.
    calls, svc, saved = _install_oee(variant="b5")
    try:
        data_notes.begin()
        rows = run(svc.execute(_oee_plan("STAMP 07")))
    finally:
        _restore_oee(svc, saved)
    agg = [r for r in rows if "oee_pct" in r]
    det = {r.get("equipment"): r for r in rows if r.get("equipment")}
    check("oee (b5): one aggregate row", len(agg) == 1, rows)
    if len(agg) == 1:
        a = agg[0]
        check("oee (b5): station figures",
              (a.get("work_minutes"), a.get("loss_minutes"), a.get("operating_minutes")) == (960.0, 240.0, 720.0), a)
        check("oee (b5): ratios from summed components",
              (a.get("oa_pct"), a.get("op_pct"), a.get("oq_pct"), a.get("oee_pct")) == (75.0, 4.17, 93.33, 2.92), a)
        check("oee (b5): aggregate names the station",
              (a.get("station"), a.get("workstation_code")) == ("STAMP 07", "WS-STAMP-07"), a)
    check("oee (b5): per-machine detail EQ-1",
          (det.get("EQ-1", {}).get("work_minutes"), det.get("EQ-1", {}).get("availability_pct")) == (480.0, 87.5), det.get("EQ-1"))
    check("oee (b5): per-machine detail EQ-2 (DELETED, has loss)",
          (det.get("EQ-2", {}).get("work_minutes"), det.get("EQ-2", {}).get("availability_pct")) == (480.0, 62.5), det.get("EQ-2"))
    check("oee (b5): zero-loss DELETED machine has no detail row", "EQ-3" not in det, det)





# (3) V3: proposed triple for the oee_tram_thieu_may key (ontology.yaml
# khung.cau_chung, S2 adds it at merge, GS E946); the test monkeypatches
# ktl._CAU with it because the key does not exist in the tree yet.
_TRAM_THIEU_MAY = {
    "vi": "Chưa rõ danh sách máy của trạm này: tổng OEE chỉ tính các máy đã dừng trong kỳ, máy không dừng có thể chưa được tính.",
    "en": "The station's machine list is not known: the OEE total only counts machines that stopped in the period; machines that did not stop may not be counted.",
    "ko": "이 스테이션의 설비 목록을 알 수 없습니다: OEE 합계는 해당 기간에 정지한 설비만 포함하며, 정지하지 않은 설비는 포함되지 않았을 수 있습니다.",
}


def _case_oee_no_equipment_codes():
    # (3) V3: scope with no equipment_codes — the total counts only the
    # machines that stopped, and the note says so in vi/en/ko.
    from app.adapters.oee_service import _OEE_TRAM_THIEU_MAY
    key = _OEE_TRAM_THIEU_MAY
    had = ktl._CAU.get(key)
    ktl._CAU[key] = (_TRAM_THIEU_MAY["vi"], _TRAM_THIEU_MAY["en"], _TRAM_THIEU_MAY["ko"])
    calls, svc, saved = _install_oee(variant="noeq")
    try:
        data_notes.begin()
        rows = run(svc.execute(_oee_plan("STAMP 07")))
        txt = {lg: _notes_text(lg) for lg in ("vi", "en", "ko")}
    finally:
        _restore_oee(svc, saved)
        if had is None:
            ktl._CAU.pop(key, None)
        else:
            ktl._CAU[key] = had
    agg = [r for r in rows if "oee_pct" in r]
    check("oee (3): one aggregate row", len(agg) == 1, rows)
    for lg in ("vi", "en", "ko"):
        check("oee (3): oee_tram_thieu_may %s" % lg, _TRAM_THIEU_MAY[lg] in txt[lg], txt[lg][:200])



def _case_oee_no_ws():
    # (c) API scans without a station field: line figures stay, with the note.
    calls, svc, saved = _install_oee(with_ws=False)
    try:
        data_notes.begin()
        rows = run(svc.execute(_oee_plan("STAMP 07")))
        txt = {lg: _notes_text(lg) for lg in ("vi", "en", "ko")}
    finally:
        _restore_oee(svc, saved)
    agg = [r for r in rows if "oee_pct" in r]
    check("oee (c): line figures kept", len(agg) == 1 and (agg[0].get("actual_qty"), agg[0].get("defect_count")) == (130.0, 7.0), agg)
    for lg in ("vi", "en", "ko"):
        check("oee (c): scope_tram_chua_loc %s" % lg, SCOPE_TRAM[lg] in txt[lg], txt[lg][:200])


async def _fake_load_dw_oee(plan, factory, date_from, date_to, dims):
    # Warehouse OEE is line x date grain: no station dimension at all.
    plan["dw_source"] = "sun_core"
    return {"cal_proc": {("L1", "2026-10-21", "?"): 480.0}, "proc_line": {"L1": "L1"},
            "line_loss": [{"line": "L1", "process": None, "date": "2026-10-21", "shift": "?", "minutes": 240.0, "productive": True, "classification": None, "loss_cls": None, "reason": None}],
            "mc_loss": [], "po": [], "defects": [{"line": "L1", "date": "2026-10-21", "qty": 7}],
            "scans": [{"line": "L1", "date": "2026-10-21", "po": "", "qty": 130, "ideal_minutes": 130.0, "no_tact_qty": 0.0}],
            "scan_off_range": 0, "scan_rows": 1, "scan_truncated": False, "defect_truncated": False, "dw_oee": True}


def _case_oee_dw():
    # (c) Warehouse OEE cannot be filtered by station either: same note.
    calls, svc, saved = _install_oee()
    orig = svc._load_dw_oee
    svc._load_dw_oee = _fake_load_dw_oee
    try:
        data_notes.begin()
        rows = run(svc.execute(_oee_plan("STAMP 07")))
        txt = {lg: _notes_text(lg) for lg in ("vi", "en", "ko")}
    finally:
        svc._load_dw_oee = orig
        _restore_oee(svc, saved)
    agg = [r for r in rows if "oee_pct" in r]
    check("oee (c-dw): line figures kept", len(agg) == 1 and agg[0].get("actual_qty") == 130.0, agg)
    for lg in ("vi", "en", "ko"):
        check("oee (c-dw): scope_tram_chua_loc %s" % lg, SCOPE_TRAM[lg] in txt[lg], txt[lg][:200])


def _case_oee_controls():
    # (d) Line question and specific-machine question: identical rows.
    runs = {}
    for label, equipment in (("line", None), ("machine", "EQ-1")):
        calls, svc, saved = _install_oee()
        try:
            data_notes.begin()
            runs[label] = run(svc.execute(_oee_plan(equipment)))
        finally:
            _restore_oee(svc, saved)
    check("oee (d): machine rows equal line rows", runs["machine"] == runs["line"], (runs["machine"], runs["line"]))
    agg = [r for r in runs["line"] if "oee_pct" in r]
    check("oee (d): whole-line figures", len(agg) == 1 and (agg[0].get("actual_qty"), agg[0].get("defect_count"), agg[0].get("oa_pct"), agg[0].get("op_pct"), agg[0].get("oq_pct")) == (130.0, 7.0, 50.0, 54.17, 94.62), agg)


if __name__ == "__main__":
    import logging

    logging.disable(logging.CRITICAL)
    _case_prod_unknown()
    _case_prod_station()
    _case_prod_no_ws()
    _case_prod_controls()
    _case_oee_unknown()
    _case_oee_station()
    _case_oee_station_b2()
    _case_oee_station_b4()
    _case_station_scope_running()
    _case_oee_station_b5()
    _case_oee_no_equipment_codes()
    _case_oee_no_ws()
    _case_oee_dw()
    _case_oee_controls()
    print("%s — %d loi / %d ca" % ("HONG" if FAILS else "DAT", len(FAILS), COUNT[0]))
    print("Passed: %d/%d" % (COUNT[0] - len(FAILS), COUNT[0]))
    if FAILS:
        sys.exit(1)
