# -*- coding: utf-8 -*-
"""Probe KHOAN-E956 V2 (CHI DO, khong sua code): do that 4 o V2-1..V2-4.
Dung lai harness tests/test_e942_station_production_oee.py (KG gia INDEX,
MES gia PROD_ROWS / _oee_fetch_factory) + KG gia cua no. 0 LLM, 0 MES that.
So tay (tu de-bai / E942): PROD_ROWS STAMP 07 = 10+20=30, OTHER=100, ca
line=130; OEE tram STAMP 07: actual 30, defect 2, OA 75.0, OP 4.17,
OQ 93.33, OEE 2.92; OEE ca line: actual 130, defect 7, OA 50.0,
OP 54.17, OQ 94.62; loi tram: 12 (EQ-1 2 + EQ-2 10, chia tay);
dung_may DW: EQ-1 60 + EQ-2 180 = 240 phut, lich P1 480/may.
Chay: cd Backend && python3 tests/probe_e956_v2.py
"""
import asyncio, io, json, logging, os, sys
from datetime import date
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND); sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-e956", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false", "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}), "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1", "EXTERNAL_API_TOKEN": "tok-e956", "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://xe956:x@127.0.0.1:1/khong_co"}
os.environ.update(ENV)
for _k in ("HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN"):
    os.environ.pop(_k, None)
logging.disable(logging.CRITICAL)
from app.adapters import auth_plan, data_notes, dw_reader, mes_gateway, station_scope  # noqa: E402
from app.adapters.mes_api_adapter import ApiDataAdapter, _is_station_scope, defect_recs_from_station_rows  # noqa: E402
from app.adapters.oee_service import _Rows, _loss_scope_from_plan, _station_label, get_oee_service  # noqa: E402

def run(coro):
    return asyncio.run(coro)

def _node(t, i, code, name, state="RUNNING"):
    return {"node_type": t, "node_id": i, "code": code, "name": name, "state": state, "aliases": []}

def _edge(s, si, d, di):
    return {"src_type": s, "src_id": si, "rel": "chua", "dst_type": d, "dst_id": di}

INDEX = {"factory": "FAC01", "version": "e942-sample", "nodes": [
    _node("line", 1, "L1", "Line 1"), _node("process", 10, "P1", "Press process"),
    _node("work_station", 100, "WS-STAMP-07", "STAMP 07"),
    _node("work_station", 101, "WS-OTHER", "OTHER STATION"),
    _node("equipment_id", 200, "EQ-1", "Stamping machine 1"),
    _node("equipment_id", 201, "EQ-2", "Stamping machine 2"),
], "edges": [_edge("line", 1, "process", 10), _edge("process", 10, "work_station", 100),
    _edge("process", 10, "work_station", 101), _edge("work_station", 100, "equipment_id", 200),
    _edge("work_station", 100, "equipment_id", 201)]}

async def _fake_kg_index(factory, node_types=None, **kw):
    return INDEX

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
SCOPE_TRAM_VI = "Chưa lọc được theo trạm cho số này"

class _Resp:
    def __init__(self, payload):
        self.status_code = 200; self.text = json.dumps(payload); self._payload = payload
    def json(self):
        return self._payload

def _install_stubs(gateway_rows):
    calls = []
    async def _request(method, url, params=None, json_body=None, headers=None, timeout=None, verify=None, retries=None, **kw):
        calls.append((method, url)); return _Resp(list(gateway_rows))
    saved = (dw_reader.kg_index, dw_reader.catalog_fallback, mes_gateway.request, auth_plan.token_nguoi_hoi)
    dw_reader.kg_index = _fake_kg_index; dw_reader.catalog_fallback = _fake_catalog
    mes_gateway.request = _request; auth_plan.token_nguoi_hoi = lambda: "tok-e956"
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
            out = _Rows([{"lossTime": 3600, "equipmentID": {"code": "EQ-1", "name": "Stamping machine 1"}, "lossDate": "2026-10-21", "shift": {"name": "SHIFT 1"}}, {"lossTime": 10800, "equipmentID": {"code": "EQ-2", "name": "Stamping machine 2"}, "lossDate": "2026-10-21", "shift": {"name": "SHIFT 1"}}])
        elif "/equipment-id/search-v2" in path:
            out = _Rows([{"code": "EQ-1", "name": "Stamping machine 1", "equipmentLine": {"code": "L1"}, "equipmentProcess": {"code": "P1"}}, {"code": "EQ-2", "name": "Stamping machine 2", "equipmentLine": {"code": "L1"}, "equipmentProcess": {"code": "P1"}}])
        elif "/productionOrder/search" in path:
            out = _Rows([{"planQty": 100, "planDate": "2026-10-21", "line": {"code": "L1"}, "prodOrderNo": "PO1", "tactTime": 60.0}])
        elif "/process-defect/search-v2" in path:
            out = _Rows([{"processDefect": {"workStation": {"code": "WS-STAMP-07", "process": {"line": {"code": "L1"}}}, "defectDate": "2026-10-21", "defectQty": 2}}, {"processDefect": {"workStation": {"code": "WS-OTHER", "process": {"line": {"code": "L1"}}}, "defectDate": "2026-10-21", "defectQty": 5}}])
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
    svc._fetch_all = fetch; dw_reader.kg_index = _fake_kg_index
    dw_reader.catalog_fallback = _fake_catalog; auth_plan.token_nguoi_hoi = lambda: "tok-e956"
    return calls, svc, saved

def _restore_oee(svc, saved):
    (svc._fetch_all, dw_reader.kg_index, dw_reader.catalog_fallback, auth_plan.token_nguoi_hoi) = saved

def _scope_str(scope):
    if not isinstance(scope, dict):
        return repr(scope)
    return "kind=%s station_codes=%s equipment_codes=%s is_station=%s label=%s" % (
        scope.get("kind"), scope.get("station_codes"), scope.get("equipment_codes"),
        _is_station_scope(scope), _station_label(scope))


if __name__ == "__main__":
    # V2-1 san_luong goi ten 1 may EQ-1 (so dung cua may: MES gia chi co
    # tong tram/line de doi chieu; so dung theo luat :171 la so cua may).
    calls, saved = _install_stubs(PROD_ROWS)
    try:
        sc = run(station_scope.resolve_for_plan(_prod_plan("EQ-1")))
        print("V2-1 scope EQ-1:", _scope_str(sc))
        data_notes.begin(); rows = run(ApiDataAdapter().execute(_prod_plan("EQ-1")))
        print("V2-1 prod EQ-1: sum_serialQty=%s rows=%s note_scope_tram_vi=%s" % (
            sum(r.get("serialQty") for r in rows), len(rows), SCOPE_TRAM_VI in _notes_text("vi")))
        data_notes.begin(); rows = run(ApiDataAdapter().execute(_prod_plan("STAMP 07")))
        print("V2-1 doi-chieu tram STAMP 07: sum_serialQty=%s" % sum(r.get("serialQty") for r in rows))
    finally:
        _restore_stubs(saved)
    # V2-2 oee goi ten 1 may EQ-1.
    for label, eq in (("EQ-1", "EQ-1"), ("STAMP 07", "STAMP 07")):
        calls, svc, saved = _install_oee()
        try:
            data_notes.begin(); rows = run(svc.execute(_oee_plan(eq)))
            agg = [r for r in rows if "oee_pct" in r]
            a = agg[0] if agg else {}
            print("V2-2 oee %s: agg=%s note_scope_tram_vi=%s" % (label,
                (a.get("actual_qty"), a.get("defect_count"), a.get("oa_pct"), a.get("op_pct"), a.get("oq_pct"), a.get("oee_pct"), a.get("station")), SCOPE_TRAM_VI in _notes_text("vi")))
        finally:
            _restore_oee(svc, saved)
    # V2-3 loi goi ten 1 may EQ-1: resolve -> tram cha, doc DW gia.
    calls, saved = _install_stubs(PROD_ROWS)
    try:
        sc = run(station_scope.resolve_for_plan({"filters": {"factoryCode": "TMS"}, "args": {"equipment": "EQ-1"}}))
        print("V2-3 scope EQ-1:", _scope_str(sc))
        async def _fake_run(*qs):
            return ([{"date": date(2026, 10, 21), "workstation_code": "WS-STAMP-07", "process_code": "P1", "line_code": "L1", "qty": 12.0}], [("2026-10-22",)])
        _old_run = dw_reader._run; dw_reader._run = _fake_run
        try:
            data_notes.begin()
            res = run(dw_reader.defects_by_station("TMS", sc.get("station_codes"), date(2026, 10, 21), date(2026, 10, 21)))
            recs = defect_recs_from_station_rows(res.get("rows") or [])
            print("V2-3 loi EQ-1: dw_rows=%s recs=%s total_qty=%s notes_co_ten_tram=%s" % (
                res.get("rows"), recs, sum(r.get("defectQty") for r in recs), "STAMP 07" in _notes_text("vi")))
        finally:
            dw_reader._run = _old_run
    finally:
        _restore_stubs(saved)

    # V2-4 dung_may duong DW khi scope None (nut cong_doan / line).
    DW = {"cal_proc": {("P1", "2026-10-21", "SHIFT 1"): 480.0}, "proc_line": {"P1": "L1"},
          "line_loss": [], "mc_loss": [
              {"equipment": "EQ-1", "equipment_name": "Stamping machine 1", "line": "L1", "process": "P1", "shift": "SHIFT 1", "date": "2026-10-21", "minutes": 60.0, "count": 1},
              {"equipment": "EQ-2", "equipment_name": "Stamping machine 2", "line": "L1", "process": "P1", "shift": "SHIFT 1", "date": "2026-10-21", "minutes": 180.0, "count": 1}],
          "po": [], "defects": [], "scans": []}
    async def _fake_load_dw(*a, **k):
        return dict(DW)
    for label, plan in (
            ("cong_doan P1", {"adapter": "oee", "fixed_params": {"view": "loss_machine"}, "filters": {"factoryCode": "TMS", "from": "2026-10-21", "to": "2026-10-21"}, "locale": "vi", "group_by": ["equipment"], "khung": {"doi_tuong": [{"loai": "cong_doan", "nguyen_van": "Press process"}]}}),
            ("line L1", {"adapter": "oee", "fixed_params": {"view": "loss_machine"}, "filters": {"factoryCode": "TMS", "from": "2026-10-21", "to": "2026-10-21"}, "locale": "vi", "group_by": ["equipment"], "khung": {"doi_tuong": [{"loai": "line", "nguyen_van": "Line 1"}]}}),
            ("may EQ-1", {"adapter": "oee", "fixed_params": {"view": "loss_machine"}, "filters": {"factoryCode": "TMS", "from": "2026-10-21", "to": "2026-10-21"}, "locale": "vi", "group_by": ["equipment"], "args": {"equipment": "EQ-1"}})):
        calls, svc, saved = _install_oee()
        _old_ldw = svc._load_dw; svc._load_dw = _fake_load_dw
        try:
            import copy
            sc = run(station_scope.resolve_for_plan(copy.deepcopy(plan)))
            print("V2-4 %s: scope=%s loss_scope=%s" % (label, _scope_str(sc), _loss_scope_from_plan(copy.deepcopy(plan), ["equipment"], sc)))
            data_notes.begin(); rows = run(svc.execute(copy.deepcopy(plan)))
            print("V2-4 %s: rows=%s total_loss=%s notes_vi=%r" % (label,
                [(r.get("equipment"), r.get("loss_minutes")) for r in rows], sum(r.get("loss_minutes") or 0 for r in rows), _notes_text("vi")[:300]))
        finally:
            svc._load_dw = _old_ldw; _restore_oee(svc, saved)
    print("PROBE XONG")
