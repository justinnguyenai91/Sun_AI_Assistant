# -*- coding: utf-8 -*-
"""E138-R5B — traceability and top / ordering stop reading the raw question.

C5: a truy_vet plan takes its code from the ticket's own args (ma, with
chieu / ten derived in ticket_adapter from the ticket's object kind and
direction scope). No code on the ticket -> missing ["ma"], even when the
question text itself carries a code-shaped string.

C7/C8: to_semantic_plan's order_by comes from the plan frame
(khung.sap_xep.chieu + the frame's single chi_so, or the defect count for
a defect plan) and the limit from args.top. A frame with no sap_xep gives
no order_by, and question text that contradicts the frame changes nothing.

All tickets / plans / questions below are hand-written synthetic cases.
Run: python tests/test_e138r5b_truy_vet_top.py (from the Backend directory).
"""
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(TESTS_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

fails = 0
cases = 0


def check(name, cond, extra=""):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)
    else:
        print("DUNG", name)


def ticket(**over):
    base = {
        "loai_cau": "du_lieu", "cong_cu": "", "chi_so": [], "y_dinh": "",
        "nha_may": "", "nha_may_nguyen_van": "",
        "thoi_gian": {"kieu": "khong_co", "nguyen_van": "", "don_vi": "",
                      "vi_tri": "", "so_nguyen_van": "", "ngay_nguyen_van": "",
                      "thang_nguyen_van": "", "nam_nguyen_van": "", "bat_dau": "",
                      "ket_thuc": "", "gio_bat_dau_nguyen_van": "",
                      "gio_ket_thuc_nguyen_van": "", "ca_nguyen_van": "",
                      "tu_nguyen_van": "", "den_nguyen_van": ""},
        "doi_tuong": [], "pham_vi": [], "chia_theo": [],
        "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
        "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
        "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
        "tham_chieu": "khong", "thieu": [],
        "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": [],
    }
    base.update(over)
    return base


from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

# ------------------------------------------------------------- adapter: ma
_t = ta.to_legacy_obj(ticket(
    cong_cu="truy_vet", nha_may="TMS",
    doi_tuong=[{"loai": "lo", "nguyen_van": "LOT-FAKE-1"}],
    pham_vi=[{"khoa": "huong_truy_vet", "gia_tri": "xuoi", "nguyen_van": "forward"}]))
_a = _t.get("args") or {}
check("lot ticket: ma from the object", _a.get("ma") == "LOT-FAKE-1", _a)
check("lot ticket: ten is lot_no", _a.get("ten") == "lot_no", _a)
check("lot ticket: chieu from the direction scope", _a.get("chieu") == "xuoi", _a)

_t = ta.to_legacy_obj(ticket(
    cong_cu="truy_vet", nha_may="TMS",
    doi_tuong=[{"loai": "nhan", "nguyen_van": "LB-FAKE-2"}]))
_a = _t.get("args") or {}
check("label ticket: ma from the object", _a.get("ma") == "LB-FAKE-2", _a)
check("label ticket: ten is label_no", _a.get("ten") == "label_no", _a)
check("label ticket: chieu defaults back", _a.get("chieu") == "nguoc", _a)

_t = ta.to_legacy_obj(ticket(
    cong_cu="truy_vet", nha_may="TMS",
    doi_tuong=[{"loai": "serial", "nguyen_van": "SN-FAKE-3"}],
    pham_vi=[{"khoa": "huong_truy_vet", "gia_tri": "nguoc", "nguyen_van": "back"}]))
_a = _t.get("args") or {}
# KHOAN-412 V4 (GS E207): a serial object maps to the serial contract (ten serial_no, chieu serial).
check("serial ticket: ma + serial_no + serial chain",
      _a.get("ma") == "SN-FAKE-3" and _a.get("ten") == "serial_no" and _a.get("chieu") == "serial", _a)

_t = ta.to_legacy_obj(ticket(cong_cu="truy_vet", nha_may="TMS"))
check("trace ticket without an object: no ma", "ma" not in (_t.get("args") or {}), _t.get("args"))

_t = ta.to_legacy_obj(ticket(
    cong_cu="dem_serial", nha_may="TMS",
    doi_tuong=[{"loai": "serial", "nguyen_van": "SN-FAKE-4"}]))
check("non-trace tool: object stays a code, no ma",
      (_t.get("args") or {}).get("code") == "SN-FAKE-4" and "ma" not in (_t.get("args") or {}),
      _t.get("args"))

# ------------------------------------------------- validate + rule params
_obj = ts._normalize_llm_obj(ta.to_legacy_obj(ticket(
    cong_cu="truy_vet", nha_may="TMS",
    doi_tuong=[{"loai": "lo", "nguyen_van": "LOT-FAKE-5"}],
    pham_vi=[{"khoa": "huong_truy_vet", "gia_tri": "xuoi", "nguyen_van": "forward"}])))
_plan = ts._validate(_obj, {}, None, "")
_a = (_plan or {}).get("args") or {}
check("validate keeps the trace args",
      _a.get("ma") == "LOT-FAKE-5" and _a.get("ten") == "lot_no" and _a.get("chieu") == "xuoi", _a)
_out = ts._rule_tool_params(_plan, "question text without any code", {})
check("rule params keep a coded trace plan untouched",
      ((_out or {}).get("args") or {}).get("ma") == "LOT-FAKE-5" and not (_out or {}).get("missing"), _out)

_plan = ts._validate({"kind": "data", "tool": "truy_vet",
                      "args": {"factory": "TMS", "ma": "LB-FAKE-6", "chieu": "sideways", "ten": "other"}}, {}, None, "")
_a = (_plan or {}).get("args") or {}
check("validate drops a bad chieu / ten, keeps ma",
      _a.get("ma") == "LB-FAKE-6" and "chieu" not in _a and "ten" not in _a, _a)

_bare = {"kind": "data", "tool": "truy_vet", "entity": "trace", "args": {"factory": "TMS"}}
_out = ts._rule_tool_params(_bare, "trace the label LOT-FAKE-99 for me", {})
check("no ma on the ticket: ask back, the question text is not mined",
      (_out or {}).get("missing") == ["ma"] and "ma" not in ((_out or {}).get("args") or {}), _out)
_out = ts._rule_tool_params(_bare, "", {})
check("no ma and no question text: ask back", (_out or {}).get("missing") == ["ma"], _out)

# --------------------------------------------------------------------- top
def sem(plan, text=""):
    return (ts.to_semantic_plan(plan, text) or {}).get("params") or {}

_p = {"entity": "production", "args": {"top": 5},
      "khung": {"chi_so": ["actual_production_qty"],
                "sap_xep": {"chieu": "giam", "nguyen_van": "top 5"}}}
_pm = sem(_p, "show the 5 lowest first")
check("top: limit from args.top", _pm.get("limit") == 5, _pm)
check("top: frame direction wins over contradicting text",
      _pm.get("order_by") == {"field": "actual_production_qty", "direction": "desc"}, _pm)

_p = {"entity": "production", "args": {"top": 3},
      "khung": {"chi_so": ["actual_production_qty"],
                "sap_xep": {"chieu": "tang", "nguyen_van": "top 3"}}}
check("top: tang is asc", sem(_p).get("order_by") == {"field": "actual_production_qty", "direction": "asc"}, sem(_p))

_p = {"entity": "production", "args": {"top": 5}, "khung": {"chi_so": ["actual_production_qty"]}}
check("top: no sap_xep -> no order_by", "order_by" not in sem(_p, "top 5 highest output"), sem(_p))

_p = {"entity": "defect", "args": {"top": 4},
      "khung": {"chi_so": ["defect_count", "defect_percent"],
                "sap_xep": {"chieu": "giam", "nguyen_van": "top 4"}}}
check("top: defect plan with two metrics orders by the defect count",
      sem(_p).get("order_by") == {"field": "defect_count", "direction": "desc"}, sem(_p))

_p = {"entity": "production", "args": {"top": 5},
      "khung": {"sap_xep": {"chieu": "giam", "nguyen_van": "top 5"}}}
check("top: direction without a metric -> no order_by", "order_by" not in sem(_p), sem(_p))

# --------------------------------------- V2 (a): answer-phase top from the frame
from app.ai import chi_ra_top as _crt  # noqa: E402


def _spec(khung, entity=None, group_by=None):
    plan = {"khung": khung}
    if group_by is not None:
        plan["args"] = {"group_by": group_by}
    return _crt.nhan_dien_tu_phieu(plan, entity)


check("frame top: production output desc", _spec(
    {"chi_so": ["actual_production_qty"], "sap_xep": {"chieu": "giam"}}, "production")
    == {"kind": "line", "order": "desc", "metric": "san_luong"})
check("frame top: attainment asc", _spec(
    {"chi_so": ["plan_attainment_percent"], "sap_xep": {"chieu": "tang"}}, "production")
    == {"kind": "line", "order": "asc", "metric": "dat_ke_hoach"})
check("frame top: defect desc, line by default", _spec(
    {"chi_so": ["defect_count"], "sap_xep": {"chieu": "giam"}}, "defect")
    == {"kind": "line", "order": "desc", "metric": "defect_count", "entity": "defect"})
check("frame top: loss equipment desc", _spec(
    {"chi_so": ["loss_minutes"], "sap_xep": {"chieu": "giam"}}, "loss_time", ["equipment"])
    == {"kind": "equipment", "order": "desc", "metric": "loss_minutes", "entity": "loss_time"})
check("frame top: loss asc is not answered (old rule kept)", _spec(
    {"chi_so": ["loss_minutes"], "sap_xep": {"chieu": "tang"}}, "loss_time", ["equipment"]) is None)
check("frame top: oee asc by line", _spec(
    {"chi_so": ["oee"], "sap_xep": {"chieu": "tang"}}, "oee")
    == {"kind": "line", "order": "asc", "metric": "oee_pct", "entity": "oee"})
check("frame top: no sap_xep -> None", _spec({"chi_so": ["actual_production_qty"]}, "production") is None)
check("frame top: two metrics -> None", _spec(
    {"chi_so": ["actual_production_qty", "plan_qty"], "sap_xep": {"chieu": "giam"}}, "production") is None)
check("frame top: unmapped metric -> None", _spec(
    {"chi_so": ["plan_qty"], "sap_xep": {"chieu": "giam"}}, "production") is None)
check("frame top: no plan -> None", _crt.nhan_dien_tu_phieu(None, "production") is None)
check("frame top: production frame does not leak into the metric path", _spec(
    {"chi_so": ["actual_production_qty"], "sap_xep": {"chieu": "giam"}}, "defect") is None)

# ------------------------------------------------------------- source pins
_src_ts = open(os.path.join(BACKEND_DIR, "app", "planner", "tool_selector.py"), encoding="utf-8").read()
check("source: tool_selector has no truy_vet_plan", "truy_vet_plan" not in _src_ts)
check("source: tool_selector has no _top_order_by(plan, user_input)", "_top_order_by(plan, user_input" not in _src_ts)
_src_app = open(os.path.join(BACKEND_DIR, "app", "app.py"), encoding="utf-8").read()
check("source: app.py has no truy_vet_plan", "truy_vet_plan" not in _src_app)
check("source: app.py answer phase does not read the raw question for a top spec",
      "nhan_dien(user_input" not in _src_app and "nhan_dien_chi_so(user_input" not in _src_app
      and "nhan_dien_tu_phieu" in _src_app)

print(("DAT — 0 loi / %d ca" % cases) if not fails else ("HONG — %d loi / %d ca" % (fails, cases)))
sys.exit(1 if fails else 0)
