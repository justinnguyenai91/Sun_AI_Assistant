# -*- coding: utf-8 -*-
"""PR-SCOPE — every khung.pham_vi key a tool can fill must have an adapter branch reading it.

For every (key, tool) pair in ontology khung.pham_vi and every non-null value:
run that tool's adapter with hand-written data once WITH the _scope value and
once WITHOUT. The result with scope must differ from the result without
(filtered / different source) OR carry exactly the item-2 warning sentence
(scope_ca_chua_loc). A new ontology key with no reading branch makes this
test red. No MES / Groq / warehouse: all fetches are stubbed.

Run: python tests/test_pr_scope_routing.py (from Backend).
"""
import asyncio
import contextlib
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters import views_service as vs  # noqa: E402
from app.adapters.mes_api_adapter import ApiDataAdapter  # noqa: E402
from app.adapters.oee_service import OeeService, SCAN_PATH, _Rows  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402
from app.yaml_chat import nap_chat  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def _dich_vu():
    """Service-mode declaration, same pattern as test_oee_b08e: direct adapter
    calls need an explicit service token declaration."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f("kiem_thu: " + os.path.basename(__file__)) if f else contextlib.nullcontext()


def _run(coro):
    with _dich_vu():
        return asyncio.run(coro)


with open(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app", "config", "ontology.yaml")),
          "r", encoding="utf-8") as _f:
    PHAM_VI = (nap_chat(_f) or {}).get("khung", {}).get("pham_vi", {})

CA_NOTE_VI = ktl.cau("scope_ca_chua_loc", "vi")


def _notes_vi(snap):
    return [vi for vi, _en in snap.get("notes", [])]


def _key_of(key, code):
    """Ontology key name for an API code (drives expectations, never hardcoded)."""
    for name, c in ((PHAM_VI.get(key) or {}).get("gia_tri") or {}).items():
        if c is not None and str(c) == str(code):
            return str(name)
    return None


# --------------------------------------------------------------- hand-written data
STOCK_WH = [{"material": {"code": "M1", "name": "mat 1"}, "currentQty": 10},
            {"material": {"code": "M2", "name": "mat 2"}, "currentQty": 4}]
STOCK_LINE = [{"material": {"code": "M1", "name": "mat 1"}, "currentQty": 3}]
STOCK_SUP = [{"material": {"code": "M1", "name": "mat 1"}, "currentQty": 7},
             {"material": {"code": "M3", "name": "mat 3"}, "currentQty": 2}]
DW_STOCK = [{"material_code": "M1", "material_name": "mat 1", "scope": "warehouse", "unit": "EA", "closing_qty": 10},
            {"material_code": "M1", "material_name": "mat 1", "scope": "line", "unit": "EA", "closing_qty": 3},
            {"material_code": "M1", "material_name": "mat 1", "scope": "supplier", "unit": "EA", "closing_qty": 7},
            {"material_code": "M2", "material_name": "mat 2", "scope": "warehouse", "unit": "EA", "closing_qty": 4}]

# --------------------------------------------------------------- nguon_ton / ton_kho
def run_ton_kho(key, code):
    svc = ss.SupplyService()
    scope = {"nguon_ton": code}
    rows_w = svc._view_stock(STOCK_WH, STOCK_LINE, STOCK_SUP, "TMS", scope)
    rows_w_dw = svc._view_stock_dw(DW_STOCK, "TMS", scope)
    rows_wo = svc._view_stock(STOCK_WH, STOCK_LINE, STOCK_SUP, "TMS", None)
    rows_wo_dw = svc._view_stock_dw(DW_STOCK, "TMS", None)
    check("ton_kho %s: API rows differ with scope" % _key_of(key, code), rows_w != rows_wo, rows_w)
    check("ton_kho %s: DW rows differ with scope" % _key_of(key, code), rows_w_dw != rows_wo_dw, rows_w_dw)
    return rows_w + rows_w_dw, [], rows_wo + rows_wo_dw, []


# Wording alone must not decide the stock source (the old regex is gone).
_svc0 = ss.SupplyService()
_base = _svc0._view_stock(STOCK_WH, STOCK_LINE, STOCK_SUP, "TMS", None)
# E312: wording khong con la tham so — chi scope moi loc duoc nguon ton.
check("ton_kho: scope line loc duoc (khong phai wording)",
      _svc0._view_stock(STOCK_WH, STOCK_LINE, STOCK_SUP, "TMS", {"nguon_ton": "line-stock-report"}) != _base)
check("ton_kho: scope ncc loc duoc (khong phai wording)",
      _svc0._view_stock(STOCK_WH, STOCK_LINE, STOCK_SUP, "TMS", {"nguon_ton": "supplier-stock-report"}) != _base)


# --------------------------------------------------------------- nguon_nhu_cau / can_doi_vat_tu, nhu_cau
def _demand_row(qty):
    return {"aprStatus": {"name": "APPROVED"}, "bom": {"parentCode": {"code": "FG1"}}, "qty": qty}


def run_nhu_cau(key, code):
    paths = []

    async def fake(factory, path, params):
        paths.append(path)
        if path == "/shipping/search-v2":
            return [_demand_row(10)]
        if path == "/demand/detail/search-v2":
            return [_demand_row(4)]
        if path == "/bom/flatting-bom/search":
            return [{"topCode": {"code": "FG1"}, "childCode": {"code": "M1", "name": "mat 1"}, "standQty": 2}]
        if path == "/stock-closing-report/search":
            return [{"material": {"code": "M1", "name": "mat 1"}, "currentQty": 1}]
        return []

    def _go(scope):
        svc = ss.SupplyService()
        svc._fetch = fake
        paths.clear()
        plan = {"filters": {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-31"},
                "fixed_params": {"view": "coverage"}, "raw_query": "can doi vat tu thang 8"}
        if scope is not None:
            plan["params"] = {"_scope": scope}
        rows = _run(svc.execute(plan))
        return rows, list(paths)

    rows_w, paths_w = _go({"nguon_nhu_cau": code})
    rows_wo, paths_wo = _go(None)
    check("nhu_cau %s: shipping source fetched with scope" % _key_of(key, code),
          "/shipping/search-v2" in paths_w and "/demand/detail/search-v2" not in paths_w, paths_w)
    check("nhu_cau %s: demand source fetched without scope" % _key_of(key, code),
          "/demand/detail/search-v2" in paths_wo and "/shipping/search-v2" not in paths_wo, paths_wo)
    check("nhu_cau %s: required qty differs with scope" % _key_of(key, code),
          rows_w and rows_wo and rows_w[0].get("required_qty") != rows_wo[0].get("required_qty"),
          (rows_w, rows_wo))
    check("nhu_cau %s: demand source label differs" % _key_of(key, code),
          rows_w and rows_wo and rows_w[0].get("demand_source") != rows_wo[0].get("demand_source"),
          (rows_w, rows_wo))
    return rows_w, [], rows_wo, []


# --------------------------------------------------------------- dang_chay / lich_san_xuat
def _po(no, started):
    return {"prodStatus": {"name": "IN-PROCESSING" if started else "PLANNED"},
            "line": {"code": "CA01"}, "planQty": 10, "actualQty": 5 if started else 0,
            "startTime": "2026-09-02T00:00:00Z",
            "actualStartTime": "2026-09-02T01:00:00Z" if started else None,
            "endTime": "2026-09-03T00:00:00Z", "prodOrderNo": no, "modelId": {"code": "M1"}}


def run_lich(key, code):
    svc = vs.ViewsService.__new__(vs.ViewsService)

    async def fake(factory, path, params):
        return [_po("PO1", True), _po("PO2", False)]

    svc._fetch = fake

    async def _go(scope):
        return await svc._schedule("FAC01", {"factoryPks": "1"}, "2026-09-02", "2026-09-02", "", scope)

    rows_w = _run(_go(code))
    rows_wo = _run(_go(None))
    check("lich_san_xuat %s: only started orders with scope" % _key_of(key, code),
          [r.get("po_no") for r in rows_w] == ["PO1"], rows_w)
    check("lich_san_xuat %s: all orders without scope" % _key_of(key, code),
          len(rows_wo) == 2, rows_wo)
    return rows_w, [], rows_wo, []


# Wording alone must not decide the running filter, through the real execute path.
def _run_views_execute(scope):
    svc = vs.ViewsService.__new__(vs.ViewsService)

    async def fake(factory, path, params):
        return [_po("PO1", True), _po("PO2", False)]

    svc._fetch = fake
    plan = {"filters": {"factoryCode": "TMS", "from": "2026-09-02", "to": "2026-09-02"},
            "fixed_params": {"view": "schedule"}, "raw_query": "lich san xuat dang chay"}
    if scope is not None:
        plan["params"] = {"_scope": scope}
    return _run(svc.execute(plan))


_rows_w = _run_views_execute({"dang_chay": "actualStartTime"})
check("lich_san_xuat execute: scope filters to started orders",
      [r.get("po_no") for r in _rows_w] == ["PO1"], _rows_w)
_rows_wo = _run_views_execute(None)
check("lich_san_xuat execute: raw wording alone does not filter",
      len(_rows_wo) == 2, _rows_wo)


# --------------------------------------------------------------- ca / san_luong, loi
def run_ca_generic(key, code):
    adapter = ApiDataAdapter()

    async def fake_api(plan):
        return [{"line": "L1", "actual_qty": 50}]

    adapter._execute_api = fake_api

    async def fake_note(plan, rows):
        return None

    adapter._undeclared_defect_note = fake_note

    def _go(scope):
        data_notes.begin()
        plan = {"adapter": "mes", "filters": {"factoryCode": "TMS"},
                "fixed_params": {"view": "san_luong"}, "raw_query": "san luong ca 2 hom nay"}
        if scope is not None:
            plan["params"] = {"_scope": scope}
        rows = _run(adapter.execute(plan))
        return rows, _notes_vi(data_notes.snapshot())

    rows_w, notes_w = _go({"ca": code})
    rows_wo, notes_wo = _go(None)
    check("ca %s (san_luong/loi): warning note with scope" % _key_of(key, code),
          CA_NOTE_VI in notes_w and CA_NOTE_VI not in notes_wo, notes_w)
    return rows_w, notes_w, rows_wo, notes_wo


# --------------------------------------------------------------- ca / oee, dung_may
def _cal(line, proc, day, shift, minutes):
    return {"workCalendarSummaryItem": [{"process": {"code": proc, "line": {"code": line}}, "workDate": day,
                                         "shift": {"name": shift}, "workTime": minutes}]}


def _scan(no, line, day, qty, tact):
    return {"prodOrderNo": no, "lineCode": line, "actualDate": day, "serialQty": qty, "tactTime": tact,
            "finalYn": "Y", "reflect": "Y"}


_OEE_DATA = {
    "/work-calendar/search": [_cal("L1", "P1", "2026-09-02", "SHIFT 1", 600),
                              _cal("L1", "P1", "2026-09-02", "SHIFT 2", 480),
                              _cal("L1", "P1", "2026-09-02", "SHIFT 3", 480)],
    "/production/search-v2": [
        {"workStation": {"process": {"code": "P1", "line": {"code": "L1"}}}, "lossDate": "2026-09-02",
         "shift": {"name": "SHIFT 1"}, "lossTime": 30 * 60, "lossCause": {}},
        {"workStation": {"process": {"code": "P1", "line": {"code": "L1"}}}, "lossDate": "2026-09-02",
         "shift": {"name": "SHIFT 2"}, "lossTime": 48 * 60, "lossCause": {}},
        {"workStation": {"process": {"code": "P1", "line": {"code": "L1"}}}, "lossDate": "2026-09-02",
         "shift": {"name": "SHIFT 3"}, "lossTime": 20 * 60, "lossCause": {}}],
    "/productionOrder/search": [{"prodOrderNo": "PO1", "line": {"code": "L1"}, "planDate": "2026-09-02",
                                 "planQty": 100, "tactTime": 60}],
    "/process-defect/search-v2": [{"processDefect": {"workStation": {"process": {"line": {"code": "L1"}}}},
                                                     "defectDate": "2026-09-02", "defectQty": 3}],
    SCAN_PATH: [_scan("PO1", "L1", "2026-09-02", 50, 60)],
}


def _run_oee(view, group_by, scope):
    svc = OeeService()

    async def fake(factory, path, params, token=None):
        return _Rows(_OEE_DATA.get(path, []))

    svc._fetch_all = fake

    async def go():
        data_notes.begin()
        rows = await svc.execute({"filters": {"factoryCode": "FAC01", "from": "2026-09-02", "to": "2026-09-02"},
                                  "group_by": list(group_by), "fixed_params": {"view": view},
                                  "params": {"_scope": scope} if scope is not None else {}})
        return rows, _notes_vi(data_notes.snapshot())

    return _run(go())


def run_ca_oee(key, code):
    rows_w, notes_w = _run_oee("oee", ["line"], {"ca": code})
    rows_wo, notes_wo = _run_oee("oee", ["line"], None)
    check("ca %s (oee): warning note with scope" % _key_of(key, code),
          CA_NOTE_VI in notes_w and CA_NOTE_VI not in notes_wo, notes_w)
    return rows_w, notes_w, rows_wo, notes_wo



def run_ca_dung_may(key, code):
    rows_w, notes_w = _run_oee("loss_line", ["line"], {"ca": code})
    rows_wo, notes_wo = _run_oee("loss_line", ["line"], None)
    key_name = _key_of(key, code)
    if key_name in ("ca_1", "ca_2", "ca_3"):
        n = int(key_name.split("_")[1])
        check("ca %s (dung_may): only SHIFT %d rows with scope" % (key_name, n),
              len(rows_w) == 1 and rows_w[0].get("shift") == "SHIFT %d" % n, rows_w)
        check("ca %s (dung_may): loss minutes are that shift's only" % key_name,
              rows_w and rows_w[0].get("loss_minutes") == {1: 30.0, 2: 48.0, 3: 20.0}[n], rows_w)
        check("ca %s (dung_may): no warning note when filtered" % key_name,
              CA_NOTE_VI not in notes_w, notes_w)
    else:
        check("ca %s (dung_may): warning note with scope" % key_name,
              CA_NOTE_VI in notes_w and CA_NOTE_VI not in notes_wo, notes_w)
    return rows_w, notes_w, rows_wo, notes_wo


# --------------------------------------------------------------- ontology-driven loop
READERS = {
    "nguon_ton": {"ton_kho": run_ton_kho},
    "nguon_nhu_cau": {"can_doi_vat_tu": run_nhu_cau, "nhu_cau": run_nhu_cau},
    "dang_chay": {"lich_san_xuat": run_lich},
    "ca": {"san_luong": run_ca_generic, "loi": run_ca_generic,
           "oee": run_ca_oee, "dung_may": run_ca_dung_may},
}
# Keys read by wh_service (already correct, covered by test_g6b_frame_scope_display):
# a fake key with no reader anywhere must still make this test red.
WH_ONLY_KEYS = {"loai_nhap", "loai_doi_tac", "loai_kiem_tra"}

for _key, _spec in PHAM_VI.items():
    check("scope key %s has a reader" % _key, _key in READERS or _key in WH_ONLY_KEYS)
    if _key not in READERS:
        continue
    for _tool in (_spec.get("cong_cu") or []):
        check("scope key %s has a reader for tool %s" % (_key, _tool), _tool in READERS[_key])
        if _tool not in READERS[_key]:
            continue
        for _name, _code in ((_spec.get("gia_tri") or {}).items()):
            if _code is None:
                continue
            _rows_w, _notes_w, _rows_wo, _notes_wo = READERS[_key][_tool](_key, _code)
            check("scope %s=%s (%s): rows differ or warning note present" % (_key, _name, _tool),
                  _rows_w != _rows_wo or (CA_NOTE_VI in _notes_w and CA_NOTE_VI not in _notes_wo),
                  (_rows_w, _notes_w))


# --------------------------------------------------------------- phrases fill the keys (hieu_cau fallback)
def _frame(tool, question):
    obj = {"kind": "data", "tool": tool, "args": {}, "missing": [],
           "khung": {"loai_cau": "data", "chu_the": "he_thong", "pham_vi": {},
                     "chua_hieu": [], "tham_chieu_cau_truoc": False}}
    return kiem_khung(obj, question, {}) or {}


def _scope_value(tool, question, key):
    return (_frame(tool, question).get("pham_vi", {}).get(key) or {}).get("gia_tri")


check("phrase tren_line fills nguon_ton",
      _scope_value("ton_kho", "ton tren line thang 8", "nguon_ton") == "tren_line")
check("phrase ncc fills nguon_ton",
      _scope_value("ton_kho", "ton kho nha cung cap thang 8", "nguon_ton") == "ncc")
check("phrase nxt fills nguon_ton",
      _scope_value("ton_kho", "ton trong kho thang 8", "nguon_ton") == "nxt")
check("phrase giao_hang fills nguon_nhu_cau",
      _scope_value("can_doi_vat_tu", "nhu cau giao hang thang 8", "nguon_nhu_cau") == "giao_hang")
check("phrase dang_chay fills dang_chay",
      _scope_value("lich_san_xuat", "lich san xuat dang chay", "dang_chay") == "da_bat_dau")
check("phrase line stock (ko) fills nguon_ton",
      _scope_value("ton_kho", "7\uc6d4 \ub77c\uc778 \uc7ac\uace0", "nguon_ton") == "tren_line")
check("phrase napphum (ko) fills nguon_nhu_cau",
      _scope_value("nhu_cau", "8\uc6d4 \ub0a9\ud488 \uacc4\ud68d", "nguon_nhu_cau") == "giao_hang")
check("phrase jinhaeng jung (ko) fills dang_chay",
      _scope_value("lich_san_xuat", "\uc0dd\uc0b0 \uc77c\uc815 \uc9c4\ud589 \uc911", "dang_chay") == "da_bat_dau")
check("two nguon_ton phrases leave the key unset",
      _scope_value("ton_kho", "ton tren line va nha cung cap thang 8", "nguon_ton") is None)

print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)

