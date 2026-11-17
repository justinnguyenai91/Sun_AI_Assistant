# -*- coding: utf-8 -*-
"""KHOAN-KO-CHONCAP-V2: choice labels (vi/en/ko) at the six call sites.

Korean comes only from ontology.yaml ``labels`` through the shared
``unsupported_reason.label`` reader. Vietnamese/English stay exactly as on
the base (5eb28650). A missing Korean label must fail this test, never fall
back silently at runtime for a covered key.
Run from Backend: python tests/test_ko_choncap.py
"""
import ast
import os
import sys
import types

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

# Same offline environment as test_b105: importing app.app validates settings.
import json as _json

os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": _json.dumps({"TMS": "http://mes-a.invalid"}),
    "EXTERNAL_API_TOKEN": "dich-vu-gia-ko-choncap", "OEE_API_TOKEN": "dich-vu-gia-ko-choncap",
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "API_KEYS": "khoa-api-sun-ko-choncap",
    "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost", "BACKEND": "groq",
    "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://ko-choncap:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
})
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + ["MES_API_TOKEN"]:
    os.environ.pop(_k, None)

# app.ai.groq_keys is absent from this snapshot; stub it before importing app.
if "app.ai.groq_keys" not in sys.modules:
    sys.modules["app.ai.groq_keys"] = types.ModuleType("app.ai.groq_keys")

import yaml  # noqa: E402

ONTOLOGY = yaml.safe_load(open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8"))
LABELS = ONTOLOGY["labels"]

import app.app as app  # noqa: E402

CHECKS = []
FAILURES = []


def check(name, cond, got=None):
    CHECKS.append(name)
    if not cond:
        FAILURES.append("%s :: %r" % (name, got))


# Vietnamese/English pinned from the base; Korean is read from labels below.
METRIC = {
    "loss_time": ("loss time (thời gian dừng máy)", "downtime (loss time)"),
    "defect": ("lỗi", "defects"),
    "maintenance": ("lượt bảo trì", "maintenance records"),
    "inspection": ("phiếu kiểm tra chất lượng", "inspection records"),
    "goods_receipt": ("phiếu nhập kho", "goods receipts"),
    "goods_issue": ("phiếu xuất kho", "goods issues"),
    "production": ("dữ liệu sản lượng", "production data"),
    "oee": ("dữ liệu OEE", "OEE data"),
}
ENDPOINT = {
    "/productionOrder/search": ("production_order_search", "sản lượng / lệnh sản xuất", "production orders"),
    "/production-result/details/search": ("production_result_search", "kết quả sản xuất", "production results"),
    "/process-defect/search-v2": ("process_defect_search", "lỗi chất lượng", "quality defects"),
    "/production/search-v2": ("production_line_downtime_search", "thời gian dừng theo line", "line downtime"),
    "/loss-time/machine/search-v2": ("machine_downtime_search", "thời gian dừng theo máy", "machine downtime"),
    "/work-calendar/search": ("work_calendar_search", "lịch làm việc", "work calendar"),
    "/equipment-id/search-v2": ("equipment_search", "danh mục thiết bị", "equipment master"),
    "/gr/purchase/search": ("purchase_goods_receipt_search", "nhập kho mua hàng", "purchase goods receipt"),
    "/gr/production/search": ("production_goods_receipt_search", "nhập kho sản xuất", "production goods receipt"),
    "/gi/shipping/search": ("goods_issue_search", "xuất kho", "goods issue"),
    "/inspection/search": ("inspection_search", "kiểm tra chất lượng", "inspection"),
    "/pm-result/search": ("maintenance_search", "bảo trì", "maintenance"),
    "/stock-closing-report/search": ("warehouse_stock_search", "tồn kho", "warehouse stock"),
    "/line-stock-report/search": ("line_stock_search", "tồn trên line", "line stock"),
    "/supplier-stock-report/search": ("supplier_stock_search", "tồn ở nhà cung cấp", "supplier stock"),
    "/stock-movement/search-adjustment": ("stock_detail_search", "chi tiết tồn kho", "stock detail"),
    "/demand/detail/search-v2": ("demand_forecast_search", "nhu cầu dự báo", "demand forecast"),
    "/shipping/search-v2": ("shipping_plan_search", "kế hoạch giao hàng", "shipping plan"),
    "/bom/flatting-bom/search": ("bom_search", "định mức BOM", "BOM"),
    "/inbound-delivery/search": ("inbound_delivery_search", "hàng đang về", "inbound delivery"),
}
SPECIAL = {
    "serial_count": ("số serial", "serial count"),
    "trace": ("truy vết", "trace"),
}
KIND = {
    "lineCode": ("line", "line"),
    "equipmentCode": ("máy", "machine"),
    "modelCode": ("model", "model"),
    "materialCode": ("vật tư", "material"),
    "processCode": ("công đoạn", "process"),
    "partnerCode": ("nhà cung cấp", "supplier"),
}
ALL_KEYS = ([("metric", k) for k in METRIC] + [("endpoint", v[0]) for v in ENDPOINT.values()]
            + [("special", k) for k in SPECIAL] + [("kind", k) for k in KIND])

def ko(group, key):
    entry = LABELS.get(group, {}).get(key) or {}
    return entry.get("ko")


# (1) Every key used at the six sites has a non-empty Korean label, and every
# labels value is exactly a {vi, en, ko} triple (same rule as test_b105 F).
for group, key in ALL_KEYS:
    entry = LABELS.get(group, {}).get(key)
    check("labels %s.%s exists" % (group, key), isinstance(entry, dict), entry)
    if isinstance(entry, dict):
        check("labels %s.%s keys are vi/en/ko" % (group, key), set(entry) == {"vi", "en", "ko"}, entry)
        check("labels %s.%s ko non-empty" % (group, key), bool(str(entry.get("ko") or "").strip()), entry)
for group, table in (("endpoint", ENDPOINT), ("special", SPECIAL), ("kind", KIND)):
    for key, values in table.items():
        k = values[0] if group == "endpoint" else key
        vi, en = (values[1], values[2]) if group == "endpoint" else values
        entry = LABELS.get(group, {}).get(k) or {}
        check("labels %s.%s vi/en match base" % (group, k),
              entry.get("vi") == vi and entry.get("en") == en, entry)

# (2) The shared helper returns the pinned vi/en and the labels Korean.
HELPER = getattr(app, "_label_for_locale", None)


def expect(group, key, vi, en):
    for loc, want in (("vi", vi), ("en", en), ("ko", ko(group, key))):
        got = HELPER(group, key, vi, en, loc) if HELPER else None
        check("helper %s.%s %s" % (group, key, loc), want is not None and got == want, got)


for key, (vi, en) in METRIC.items():
    expect("metric", key, vi, en)
for path, (key, vi, en) in ENDPOINT.items():
    expect("endpoint", key, vi, en)
for key, (vi, en) in SPECIAL.items():
    expect("special", key, vi, en)
for key, (vi, en) in KIND.items():
    expect("kind", key, vi, en)

# Site 3: endpoint labels for all 20 endpoints; unknown endpoint unchanged.
for path, (key, vi, en) in ENDPOINT.items():
    for loc, want in (("vi", vi), ("en", en), ("ko", ko("endpoint", key))):
        got = app._endpoint_label(path, loc)
        check("endpoint %s %s" % (key, loc), want is not None and got == want, got)
check("endpoint unknown passthrough", app._endpoint_label("/no/such", "ko") == "/no/such")

# Sites 4/5: empty answer and filter line for every entity.
for key, (vi, en) in METRIC.items():
    plan = {"entity": key, "filters": {"from": "2026-11-02", "to": "2026-11-02", "factoryCode": "TMS"}}
    for loc, want in (("vi", vi), ("en", en), ("ko", ko("metric", key))):
        got = app._empty_result_core(plan, loc)
        check("empty %s %s" % (key, loc), want is not None and want in got, got)
        got = app._dong_bo_loc(plan, loc)
        check("filter-line %s %s" % (key, loc), want is not None and want in got, got)

# Site 6: frame line for every entity and special key (vi/en strip the
# "dữ liệu "/" data" wrapper the frame drops; Korean has no wrapper).
for key, (vi, en) in list(METRIC.items()) + list(SPECIAL.items()):
    group = "special" if key in SPECIAL else "metric"
    plan = {"entity": key, "filters": {"from": "2026-11-02", "to": "2026-11-02", "factoryCode": "TMS"}}
    want_vi = vi[len("dữ liệu "):] if vi.startswith("dữ liệu ") else vi
    want_en = en[:-len(" data")] if en.endswith(" data") else en
    for loc, want in (("vi", want_vi), ("en", want_en), ("ko", ko(group, key))):
        got = app._khung_tu_ke_hoach(plan, loc)
        check("frame %s %s" % (key, loc), want is not None and isinstance(got, str) and want.casefold() in got.casefold(), got)

# Site 1: machine-unsupported question lists equipment tools in the locale.
for loc, want in (("vi", METRIC["loss_time"][0]), ("en", METRIC["loss_time"][1]),
                  ("ko", ko("metric", "loss_time"))):
    out = {}
    ok = app._xu_ly_may_chung([{"ma": "M1", "ten": "May 1"}], {"kind": "data", "tool": "san_luong"},
                              loc, "nm", {}, out)
    cau = out.get("hoi", ("", ""))[1]
    check("machine-question %s" % loc, ok and bool(want) and want in cau, cau)
    if loc == "ko":
        check("machine-question ko has no English fallback", METRIC["loss_time"][1] not in cau, cau)

# Site 2: _kiem_ma_go asks with the shared helper (AST pin); the helper
# probes above cover all six kind keys. No chon_cap call may remain outside
# the helper anywhere in app.py.
_src = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
_tree = ast.parse(_src)
_helper_ids = set()
for node in ast.walk(_tree):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "_label_for_locale":
        _helper_ids = {id(n) for n in ast.walk(node)}
for node in ast.walk(_tree):
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "chon_cap":
        check("chon_cap only inside _label_for_locale", id(node) in _helper_ids, ast.dump(node)[:120])
for node in ast.walk(_tree):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "_kiem_ma_go":
        calls = [n for n in ast.walk(node) if isinstance(n, ast.Call)
                 and isinstance(n.func, ast.Name) and n.func.id == "_label_for_locale"]
        check("site2 _kiem_ma_go uses _label_for_locale with kind",
              any(c.args and getattr(c.args[0], "value", None) == "kind" for c in calls),
              [ast.dump(c)[:100] for c in calls])

# (3) No parallel source file; no new Hangul in app.py (343 on the base).
check("no config/khung_tra_loi.yaml",
      not os.path.exists(os.path.join(BACKEND, "app", "config", "khung_tra_loi.yaml")))
_hangul = sum(1 for c in _src if "\uac00" <= c <= "\ud7a3")
check("no new Hangul in app.py", _hangul == 343, _hangul)

print("test_ko_choncap: %d checks, %d failures" % (len(CHECKS), len(FAILURES)))
for failure in FAILURES:
    print("FAIL " + failure)
print("%s — %d loi / %d ca" % ("DAT" if not FAILURES else "CO LOI", len(FAILURES), len(CHECKS)))
sys.exit(1 if FAILURES else 0)
