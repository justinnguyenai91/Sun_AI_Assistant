# -*- coding: utf-8 -*-
"""Multi-source stock scope (KHOAN-TON-DA-NGUON-V1, M2).

A question naming more than one stock source (ontology pham_vi.nguon_ton,
declared multi-value with multi_value) carries the SET of those sources in the
scope; the stock view then shows only the asked sources' columns and keeps
only rows with at least one asked source non-zero. A set containing the
warehouse source (nxt) is a union too: warehouse + line, warehouse +
supplier, all three; it never carries factory_stock_qty. One source, or no
source stated, keeps the current behaviour byte for byte. Other scope keys stay
single-value: only a key declared multi-value may hold a list.

0 Groq / MES / DB. Run: python tests/test_stock_multi_source.py (from Backend).
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, BACKEND)

fails = total = 0


def check(name, cond, extra=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)


from app.yaml_chat import nap_chat  # noqa: E402
from app.adapters.supply_service import SupplyService  # noqa: E402
from app.planner.hieu_cau import _pham_vi  # noqa: E402
from app.planner.tool_selector import frame_scope_params  # noqa: E402

with open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8") as _f:
    _ONT = nap_chat(_f) or {}
_DM = (_ONT.get("khung") or {}).get("pham_vi") or {}

# Hand-written fixture with the same shape as the BAI56 stock fixture:
# warehouse M1 50 / M2 80 / FG1 30 / M4 0; line M1 20 / M3 5; supplier M3 7.
_WH = [{"material": {"code": c, "name": n}, "currentQty": q}
        for c, n, q in (("M1", "VT 1", 50), ("M2", "VT 2", 80), ("FG1", "TP 1", 30), ("M4", "VT 4", 0))]
_LN = [{"material": {"code": c, "name": n}, "currentQty": q}
        for c, n, q in (("M1", "VT 1", 20), ("M3", "VT 3", 5))]
_SP = [{"material": {"code": "M3", "name": "VT 3"}, "currentQty": 7}]
_DW = [{"scope": s, "material_code": m, "material_name": "VT " + m, "unit": u, "closing_qty": q}
        for s, m, u, q in (("warehouse", "M1", "EA", 10.0), ("line", "M1", "EA", 4.0),
                            ("supplier", "M2", "KG", 2.5), ("warehouse", "M2", "KG", 1.0),
                            ("warehouse", "M1", "KG", 3.0))]
_SVC = SupplyService()


def _qty_summary(rows):
    """[(material_code, ((column, value), ...))], quantity columns only."""
    return [(r["material_code"], tuple(sorted((k, v) for k, v in r.items() if k.endswith("_qty"))))
            for r in rows]


def _scope_of(question, llm_frame=None):
    pv = _pham_vi(llm_frame if llm_frame is not None else {}, _DM, "ton_kho", None, question, question)
    params = frame_scope_params({"pham_vi": pv}, "ton_kho")
    return pv, params.get("_scope", {})


# (question, expected pham_vi value, expected scope value, expected API rows)
# The Vietnamese warehouse question states no ontology warehouse phrase
# ("ton kho" alone matches no nxt phrase), so it stays unscoped on purpose:
# the current no-source behaviour, five rows with every column, is preserved.
_CASES = [
    ("vi", "line_sup", "t\u1ed3n tr\u00ean line v\u00e0 nh\u00e0 cung c\u1ea5p TMS th\u00e1ng 9/2026",
     ["tren_line", "ncc"], ["line-stock-report", "supplier-stock-report"],
     [("M1", (("line_stock_qty", 20.0), ("supplier_stock_qty", 0.0))),
      ("M3", (("line_stock_qty", 5.0), ("supplier_stock_qty", 7.0)))]),
    ("vi", "line", "t\u1ed3n tr\u00ean line TMS th\u00e1ng 9/2026",
     "tren_line", "line-stock-report",
     [("M1", (("line_stock_qty", 20.0), ("stock_qty", 50.0))),
      ("M3", (("line_stock_qty", 5.0), ("stock_qty", 0.0)))]),
    ("vi", "sup", "t\u1ed3n \u1edf nh\u00e0 cung c\u1ea5p TMS th\u00e1ng 9/2026",
     "ncc", "supplier-stock-report", [("M3", (("supplier_stock_qty", 7.0),))]),
    ("vi", "wh", "t\u1ed3n kho TMS th\u00e1ng 9/2026", None, None,
     [("M2", (("factory_stock_qty", 80.0), ("line_stock_qty", 0.0), ("stock_qty", 80.0), ("supplier_stock_qty", 0.0))),
      ("M1", (("factory_stock_qty", 70.0), ("line_stock_qty", 20.0), ("stock_qty", 50.0), ("supplier_stock_qty", 0.0))),
      ("FG1", (("factory_stock_qty", 30.0), ("line_stock_qty", 0.0), ("stock_qty", 30.0), ("supplier_stock_qty", 0.0))),
      ("M3", (("factory_stock_qty", 5.0), ("line_stock_qty", 5.0), ("stock_qty", 0.0), ("supplier_stock_qty", 7.0))),
      ("M4", (("factory_stock_qty", 0.0), ("line_stock_qty", 0.0), ("stock_qty", 0.0), ("supplier_stock_qty", 0.0)))]),
    ("en", "line_sup", "line stock and supplier stock for TMS September 2026",
     ["tren_line", "ncc"], ["line-stock-report", "supplier-stock-report"],
     [("M1", (("line_stock_qty", 20.0), ("supplier_stock_qty", 0.0))),
      ("M3", (("line_stock_qty", 5.0), ("supplier_stock_qty", 7.0)))]),
    ("en", "line", "line stock for TMS September 2026",
     "tren_line", "line-stock-report",
     [("M1", (("line_stock_qty", 20.0), ("stock_qty", 50.0))),
      ("M3", (("line_stock_qty", 5.0), ("stock_qty", 0.0)))]),
    ("en", "sup", "supplier stock for TMS September 2026",
     "ncc", "supplier-stock-report", [("M3", (("supplier_stock_qty", 7.0),))]),
    ("en", "wh", "warehouse stock for TMS September 2026",
     "nxt", "stock-closing-report",
     [("M2", (("stock_qty", 80.0),)), ("M1", (("stock_qty", 50.0),)), ("FG1", (("stock_qty", 30.0),))]),
    ("ko", "line_sup", "2026\ub144 9\uc6d4 TMS \ub77c\uc778 \uc7ac\uace0 \ubc0f \ud611\ub825\uc0ac \uc7ac\uace0",
     ["tren_line", "ncc"], ["line-stock-report", "supplier-stock-report"],
     [("M1", (("line_stock_qty", 20.0), ("supplier_stock_qty", 0.0))),
      ("M3", (("line_stock_qty", 5.0), ("supplier_stock_qty", 7.0)))]),
    ("ko", "line", "2026\ub144 9\uc6d4 TMS \ub77c\uc778 \uc7ac\uace0",
     "tren_line", "line-stock-report",
     [("M1", (("line_stock_qty", 20.0), ("stock_qty", 50.0))),
      ("M3", (("line_stock_qty", 5.0), ("stock_qty", 0.0)))]),
    ("ko", "sup", "2026\ub144 9\uc6d4 TMS \ud611\ub825\uc0ac \uc7ac\uace0",
     "ncc", "supplier-stock-report", [("M3", (("supplier_stock_qty", 7.0),))]),
    ("ko", "wh", "2026\ub144 9\uc6d4 TMS \ucc3d\uace0 \uc7ac\uace0",
     "nxt", "stock-closing-report",
     [("M2", (("stock_qty", 80.0),)), ("M1", (("stock_qty", 50.0),)), ("FG1", (("stock_qty", 30.0),))]),
    ("vi", "wh_line", "t\u1ed3n trong kho v\u00e0 tr\u00ean line TMS th\u00e1ng 9/2026",
     ["tren_line", "nxt"], ["line-stock-report", "stock-closing-report"],
     [("M1", (("line_stock_qty", 20.0), ("stock_qty", 50.0))),
      ("M3", (("line_stock_qty", 5.0), ("stock_qty", 0.0))),
      ("M2", (("line_stock_qty", 0.0), ("stock_qty", 80.0))),
      ("FG1", (("line_stock_qty", 0.0), ("stock_qty", 30.0)))]),
    ("vi", "wh_sup", "t\u1ed3n trong kho v\u00e0 nh\u00e0 cung c\u1ea5p TMS th\u00e1ng 9/2026",
     ["ncc", "nxt"], ["supplier-stock-report", "stock-closing-report"],
     [("M3", (("stock_qty", 0.0), ("supplier_stock_qty", 7.0))),
      ("M2", (("stock_qty", 80.0), ("supplier_stock_qty", 0.0))),
      ("M1", (("stock_qty", 50.0), ("supplier_stock_qty", 0.0))),
      ("FG1", (("stock_qty", 30.0), ("supplier_stock_qty", 0.0)))]),
    ("vi", "wh_line_sup", "t\u1ed3n trong kho, tr\u00ean line v\u00e0 nh\u00e0 cung c\u1ea5p TMS th\u00e1ng 9/2026",
     ["tren_line", "ncc", "nxt"], ["line-stock-report", "supplier-stock-report", "stock-closing-report"],
     [("M1", (("line_stock_qty", 20.0), ("stock_qty", 50.0), ("supplier_stock_qty", 0.0))),
      ("M3", (("line_stock_qty", 5.0), ("stock_qty", 0.0), ("supplier_stock_qty", 7.0))),
      ("M2", (("line_stock_qty", 0.0), ("stock_qty", 80.0), ("supplier_stock_qty", 0.0))),
      ("FG1", (("line_stock_qty", 0.0), ("stock_qty", 30.0), ("supplier_stock_qty", 0.0)))]),
    ("en", "wh_line", "warehouse stock and line stock for TMS September 2026",
     ["tren_line", "nxt"], ["line-stock-report", "stock-closing-report"],
     [("M1", (("line_stock_qty", 20.0), ("stock_qty", 50.0))),
      ("M3", (("line_stock_qty", 5.0), ("stock_qty", 0.0))),
      ("M2", (("line_stock_qty", 0.0), ("stock_qty", 80.0))),
      ("FG1", (("line_stock_qty", 0.0), ("stock_qty", 30.0)))]),
    ("en", "wh_sup", "warehouse stock and supplier stock for TMS September 2026",
     ["ncc", "nxt"], ["supplier-stock-report", "stock-closing-report"],
     [("M3", (("stock_qty", 0.0), ("supplier_stock_qty", 7.0))),
      ("M2", (("stock_qty", 80.0), ("supplier_stock_qty", 0.0))),
      ("M1", (("stock_qty", 50.0), ("supplier_stock_qty", 0.0))),
      ("FG1", (("stock_qty", 30.0), ("supplier_stock_qty", 0.0)))]),
    ("en", "wh_line_sup", "warehouse stock, line stock and supplier stock for TMS September 2026",
     ["tren_line", "ncc", "nxt"], ["line-stock-report", "supplier-stock-report", "stock-closing-report"],
     [("M1", (("line_stock_qty", 20.0), ("stock_qty", 50.0), ("supplier_stock_qty", 0.0))),
      ("M3", (("line_stock_qty", 5.0), ("stock_qty", 0.0), ("supplier_stock_qty", 7.0))),
      ("M2", (("line_stock_qty", 0.0), ("stock_qty", 80.0), ("supplier_stock_qty", 0.0))),
      ("FG1", (("line_stock_qty", 0.0), ("stock_qty", 30.0), ("supplier_stock_qty", 0.0)))]),
    ("ko", "wh_line", "2026\ub144 9\uc6d4 TMS \ucc3d\uace0 \uc7ac\uace0\uc640 \ub77c\uc778 \uc7ac\uace0",
     ["tren_line", "nxt"], ["line-stock-report", "stock-closing-report"],
     [("M1", (("line_stock_qty", 20.0), ("stock_qty", 50.0))),
      ("M3", (("line_stock_qty", 5.0), ("stock_qty", 0.0))),
      ("M2", (("line_stock_qty", 0.0), ("stock_qty", 80.0))),
      ("FG1", (("line_stock_qty", 0.0), ("stock_qty", 30.0)))]),
    ("ko", "wh_sup", "2026\ub144 9\uc6d4 TMS \ucc3d\uace0 \uc7ac\uace0\uc640 \ud611\ub825\uc0ac \uc7ac\uace0",
     ["ncc", "nxt"], ["supplier-stock-report", "stock-closing-report"],
     [("M3", (("stock_qty", 0.0), ("supplier_stock_qty", 7.0))),
      ("M2", (("stock_qty", 80.0), ("supplier_stock_qty", 0.0))),
      ("M1", (("stock_qty", 50.0), ("supplier_stock_qty", 0.0))),
      ("FG1", (("stock_qty", 30.0), ("supplier_stock_qty", 0.0)))]),
    ("ko", "wh_line_sup", "2026\ub144 9\uc6d4 TMS \ucc3d\uace0 \uc7ac\uace0, \ub77c\uc778 \uc7ac\uace0\uc640 \ud611\ub825\uc0ac \uc7ac\uace0",
     ["tren_line", "ncc", "nxt"], ["line-stock-report", "supplier-stock-report", "stock-closing-report"],
     [("M1", (("line_stock_qty", 20.0), ("stock_qty", 50.0), ("supplier_stock_qty", 0.0))),
      ("M3", (("line_stock_qty", 5.0), ("stock_qty", 0.0), ("supplier_stock_qty", 7.0))),
      ("M2", (("line_stock_qty", 0.0), ("stock_qty", 80.0), ("supplier_stock_qty", 0.0))),
      ("FG1", (("line_stock_qty", 0.0), ("stock_qty", 30.0), ("supplier_stock_qty", 0.0)))]),
]

for _lg, _tag, _q, _pv_want, _scope_want, _rows_want in _CASES:
    _pv, _scope = _scope_of(_q)
    _got_pv = (_pv.get("nguon_ton") or {}).get("gia_tri") if "nguon_ton" in _pv else None
    check("%s %s: pham_vi.nguon_ton is %r" % (_lg, _tag, _pv_want), _got_pv == _pv_want,
          json.dumps(_pv, ensure_ascii=False))
    check("%s %s: scope.nguon_ton is %r" % (_lg, _tag, _scope_want),
          _scope.get("nguon_ton") == _scope_want, json.dumps(_scope, ensure_ascii=False))
    check("%s %s: view rows and columns" % (_lg, _tag),
          _qty_summary(_SVC._view_stock(_WH, _LN, _SP, "TMS", _q, _scope)) == _rows_want,
          repr(_qty_summary(_SVC._view_stock(_WH, _LN, _SP, "TMS", _q, _scope))))


# The model may state the set itself, as a list, for a declared multi-value key.
_pv, _scope = _scope_of("t\u1ed3n tr\u00ean line v\u00e0 nh\u00e0 cung c\u1ea5p TMS th\u00e1ng 9/2026",
                        {"nguon_ton": {"gia_tri": ["tren_line", "ncc"], "nguyen_van": "tr\u00ean line"}})
check("llm list: pham_vi keeps the list", (_pv.get("nguon_ton") or {}).get("gia_tri") == ["tren_line", "ncc"],
      json.dumps(_pv, ensure_ascii=False))
check("llm list: scope maps every value", _scope.get("nguon_ton") == ["line-stock-report", "supplier-stock-report"],
      json.dumps(_scope, ensure_ascii=False))

# A model value plus a second value stated in the question still yields the set.
_pv, _scope = _scope_of("t\u1ed3n tr\u00ean line v\u00e0 nh\u00e0 cung c\u1ea5p TMS th\u00e1ng 9/2026",
                        {"nguon_ton": {"gia_tri": "tren_line", "nguyen_van": "tr\u00ean line"}})
check("llm single + stated second: merged to the set",
      (_pv.get("nguon_ton") or {}).get("gia_tri") == ["tren_line", "ncc"], json.dumps(_pv, ensure_ascii=False))

# One value stated stays a single string, exactly as before.
_pv, _scope = _scope_of("t\u1ed3n tr\u00ean line TMS th\u00e1ng 9/2026",
                        {"nguon_ton": {"gia_tri": "tren_line", "nguyen_van": "tr\u00ean line"}})
check("llm single, one stated: stays a string",
      (_pv.get("nguon_ton") or {}).get("gia_tri") == "tren_line", json.dumps(_pv, ensure_ascii=False))
check("llm single, one stated: scope stays a string", _scope.get("nguon_ton") == "line-stock-report",
      json.dumps(_scope, ensure_ascii=False))

# Other scope keys stay single-value even when the model sends a list.
_pv_ca = _pham_vi({"ca": {"gia_tri": ["ca_1", "ca_2"], "nguyen_van": "ca 1"}}, _DM, "san_luong", None,
                   "ca 1 ca 2", "ca 1 ca 2")
check("ca list: dropped, key stays single-value only", "ca" not in _pv_ca, json.dumps(_pv_ca, ensure_ascii=False))

# The row keeper already uses OR for the set: one asked source non-zero keeps the row.
check("keep: line 0 + supplier 7 keeps the row", SupplyService._stock_keep(True, True, 0.0, 7.0))
check("keep: both asked sources 0 drops the row", not SupplyService._stock_keep(True, True, 0.0, 0.0))
check("keep: warehouse 5 + line 0 keeps the row", SupplyService._stock_keep(True, False, 0.0, 0.0, True, 5.0))
check("keep: asked warehouse + line both 0 drops the row", not SupplyService._stock_keep(True, False, 0.0, 0.0, True, 0.0))

# Closed-period warehouse view follows the same scope set.
_dw_both = _SVC._view_stock_dw([dict(r) for r in _DW], "TMS", "ton kho thang 9",
                                {"nguon_ton": ["line-stock-report", "supplier-stock-report"]})
check("dw line+sup: rows", [(r["material_code"], r["unit"]) for r in _dw_both] == [("M1", "EA"), ("M2", "KG")],
      repr(_dw_both))
check("dw line+sup: columns", [sorted(k for k in r if k.endswith("_qty")) for r in _dw_both] ==
      [["line_stock_qty", "supplier_stock_qty"], ["line_stock_qty", "supplier_stock_qty"]], repr(_dw_both))
check("dw line+sup: values", [(r["line_stock_qty"], r["supplier_stock_qty"]) for r in _dw_both] == [(4.0, 0.0), (0.0, 2.5)],
      repr(_dw_both))
_dw_wh_line = _SVC._view_stock_dw([dict(r) for r in _DW], "TMS", "ton kho thang 9",
                                  {"nguon_ton": ["stock-closing-report", "line-stock-report"]})
check("dw wh+line: rows", [(r["material_code"], r["unit"]) for r in _dw_wh_line] == [("M1", "EA"), ("M1", "KG"), ("M2", "KG")],
      repr(_dw_wh_line))
check("dw wh+line: columns", [sorted(k for k in r if k.endswith("_qty")) for r in _dw_wh_line] ==
      [["line_stock_qty", "stock_qty"], ["line_stock_qty", "stock_qty"], ["line_stock_qty", "stock_qty"]], repr(_dw_wh_line))
check("dw wh+line: values", [(r["line_stock_qty"], r["stock_qty"]) for r in _dw_wh_line] == [(4.0, 10.0), (0.0, 3.0), (0.0, 1.0)],
      repr(_dw_wh_line))
_dw_wh_sup = _SVC._view_stock_dw([dict(r) for r in _DW], "TMS", "ton kho thang 9",
                                 {"nguon_ton": ["stock-closing-report", "supplier-stock-report"]})
check("dw wh+sup: rows", [(r["material_code"], r["unit"]) for r in _dw_wh_sup] == [("M2", "KG"), ("M1", "EA"), ("M1", "KG")],
      repr(_dw_wh_sup))
check("dw wh+sup: columns", [sorted(k for k in r if k.endswith("_qty")) for r in _dw_wh_sup] ==
      [["stock_qty", "supplier_stock_qty"], ["stock_qty", "supplier_stock_qty"], ["stock_qty", "supplier_stock_qty"]], repr(_dw_wh_sup))
check("dw wh+sup: values", [(r["supplier_stock_qty"], r["stock_qty"]) for r in _dw_wh_sup] == [(2.5, 1.0), (0.0, 10.0), (0.0, 3.0)],
      repr(_dw_wh_sup))
_dw_all = _SVC._view_stock_dw([dict(r) for r in _DW], "TMS", "ton kho thang 9",
                              {"nguon_ton": ["stock-closing-report", "line-stock-report", "supplier-stock-report"]})
check("dw all three: rows", [(r["material_code"], r["unit"]) for r in _dw_all] == [("M1", "EA"), ("M2", "KG"), ("M1", "KG")],
      repr(_dw_all))
check("dw all three: values", [(r["line_stock_qty"], r["supplier_stock_qty"], r["stock_qty"]) for r in _dw_all] ==
      [(4.0, 0.0, 10.0), (0.0, 2.5, 1.0), (0.0, 0.0, 3.0)], repr(_dw_all))
_dw_wh = _SVC._view_stock_dw([dict(r) for r in _DW], "TMS", "ton kho thang 9", {"nguon_ton": "stock-closing-report"})
check("dw wh single: rows and values",
      [(r["material_code"], r["unit"], r["stock_qty"]) for r in _dw_wh] ==
      [("M1", "EA", 10.0), ("M1", "KG", 3.0), ("M2", "KG", 1.0)], repr(_dw_wh))
check("dw wh single: columns", [sorted(k for k in r if k.endswith("_qty")) for r in _dw_wh] ==
      [["stock_qty"], ["stock_qty"], ["stock_qty"]], repr(_dw_wh))
_dw_line = _SVC._view_stock_dw([dict(r) for r in _DW], "TMS", "ton kho thang 9", {"nguon_ton": "line-stock-report"})
check("dw line: one row, warehouse + line columns",
      [(r["material_code"], sorted(k for k in r if k.endswith("_qty"))) for r in _dw_line] ==
      [("M1", ["line_stock_qty", "stock_qty"])], repr(_dw_line))
_dw_none = _SVC._view_stock_dw([dict(r) for r in _DW], "TMS", "ton kho thang 9", {})
check("dw no scope: every grouped row kept",
      [(r["material_code"], r["unit"]) for r in _dw_none] == [("M1", "EA"), ("M1", "KG"), ("M2", "KG")],
      repr(_dw_none))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
