# -*- coding: utf-8 -*-
"""E312-XOA (GS E589(b)): decide never invents a defect metric.

Law (from the brief, not from product code): a defect ticket grouped by
line / model / process that carries no metric runs the defect COUNT for
that dimension; it is never upgraded to defect_percent (the computed
production join). The rate runs only when the ticket asks for it (frame
chi_so carries defect_percent / a rate). Grouping by symptom keeps the
old rule: a rate is undefined per symptom, so it drops to a plain count.

GS E574: every frame here is built by the real conversion -- an
LLM-shaped ticket goes through ticket_adapter.to_legacy_obj and then
hieu_cau.kiem_khung; no checked frame is written by hand. The chain per
case is: ticket -> frame -> tool_selector.to_semantic_plan ->
DecisionEngine.decide. The no-frame case calls to_semantic_plan with no
frame at all (the non-ticket path) and must keep the old plan shape (no
_frame_metrics key).

Source check: decision_engine.py must not assign defect_percent as a
default anywhere (the removed D1 branch).

Clock pinned to 2026-11-04 through gio_vn. Pure Python, no LLM / MES /
DB. Run: python tests/test_e312_de_xoa.py (from Backend).
Last line "DAT \u2014 0 loi / N ca"."""
import io
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.setdefault("DW_READ_ENABLED", "0")

from app.dw import gio_vn  # noqa: E402

_NOW = datetime(2026, 11, 4, 10, 0, tzinfo=gio_vn.VN)
gio_vn.bay_gio = lambda now=None: _NOW  # noqa: E731
gio_vn.hom_nay = lambda now=None: _NOW.date()  # noqa: E731

from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.decision_engine import DecisionEngine  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402
from app.planner.planner import Planner  # noqa: E402
import app.adapters.mes_api_adapter as maa  # noqa: E402

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


def _tg(**kw):
    base = {"kieu": "khong_co", "nguyen_van": "", "don_vi": "", "vi_tri": "",
            "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "",
            "nam_nguyen_van": "", "bat_dau": "", "ket_thuc": "",
            "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
            "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""}
    base.update(kw)
    return base


_HOM_NAY = _tg(kieu="ky_lich", nguyen_van="hom nay", don_vi="ngay", vi_tri="nay")


def _tk(**kw):
    base = {"loai_cau": "du_lieu", "cong_cu": "loi", "chi_so": [], "y_dinh": "",
            "nha_may": "", "nha_may_nguyen_van": "", "thoi_gian": dict(_HOM_NAY),
            "doi_tuong": [], "pham_vi": [], "chia_theo": ["line"],
            "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
            "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
            "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
            "tham_chieu": "khong", "thieu": [],
            "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}
    base.update(kw)
    return base


def _run(ticket, text):
    """(semantic params, execution plan) for one real-converted ticket."""
    obj = ta.to_legacy_obj(ticket)
    khung = kiem_khung(obj, text, {}) or {}
    plan = {"tool": "loi", "entity": "defect",
            "args": {"factory": "FAC01", "from": "2026-11-04", "to": "2026-11-04",
                     "group_by": list(khung.get("chieu") or [])},
            "khung": khung}
    ts._khung_luot.set(khung)
    try:
        sp = ts.to_semantic_plan(plan, text)
    finally:
        ts._khung_luot.set(None)
    return sp["params"], DecisionEngine().decide(sp)

# ------------------------------------------------------- frame, no metric asked
for _label, _chia, _tpl in (("line", ["line"], "quality.defect_rate.line"),
                            ("model", ["model"], "quality.defect_rate.model"),
                            ("process", ["process"], "quality.process_defect.raw")):
    _params, _ep = _run(_tk(chi_so=[], chia_theo=_chia),
                        "thong ke loi theo %s hom nay" % _label)
    check("no metric by %s: empty frame metrics still ride on the plan" % _label,
          _params.get("_frame_metrics") == [], repr(_params.get("_frame_metrics")))
    check("no metric by %s: metrics stay None (defect count), no defect_percent" % _label,
          _ep.get("metrics") is None, repr(_ep.get("metrics")))
    check("no metric by %s: plain defect template %s" % (_label, _tpl),
          _ep.get("template_id") == _tpl, repr(_ep.get("template_id")))

# Same ticket, different wording -> same plan metrics (invariance).
_p1, _e1 = _run(_tk(chi_so=[]), "thong ke loi theo line hom nay")
_p2, _e2 = _run(_tk(chi_so=[]), "hom nay cac line co bao nhieu loi")
check("no metric: wording does not change the plan",
      _e1.get("metrics") is None and _e2.get("metrics") is None
      and _e1.get("template_id") == _e2.get("template_id"),
      repr((_e1.get("metrics"), _e2.get("metrics"))))

# ------------------------------------------------------- frame asks for the rate / the count
_params, _ep = _run(_tk(chi_so=["defect_percent"]), "ty le loi theo line hom nay")
check("rate by line: frame metrics ride on the plan",
      _params.get("_frame_metrics") == ["defect_percent"], repr(_params.get("_frame_metrics")))
check("rate by line: metrics = defect_percent (computed join)",
      _ep.get("metrics") == ["defect_percent"], repr(_ep.get("metrics")))

_params, _ep = _run(_tk(chi_so=["defect_count"]), "so loi theo line hom nay")
check("count by line: metrics stay None on the plain template",
      _ep.get("metrics") is None and _ep.get("template_id") == "quality.defect_rate.line",
      repr((_ep.get("metrics"), _ep.get("template_id"))))

# ------------------------------------------------------- symptom keeps the old rule
_params, _ep = _run(_tk(chi_so=["defect_percent"], chia_theo=["symptom"]),
                    "ty le loi theo dang loi hom nay")
check("rate by symptom: rate dropped, plain symptom count (old rule kept)",
      _ep.get("metrics") is None and _ep.get("template_id") == "quality.process_defect.symptom",
      repr((_ep.get("metrics"), _ep.get("template_id"))))

_params, _ep = _run(_tk(chi_so=[], chia_theo=["symptom"]), "thong ke loi theo dang loi hom nay")
check("no metric by symptom: metrics stay None",
      _ep.get("metrics") is None, repr(_ep.get("metrics")))

# ------------------------------------------------------- no frame: old plan shape
_sp = ts.to_semantic_plan({"tool": "loi", "entity": "defect",
                           "args": {"factory": "FAC01", "from": "2026-11-04", "to": "2026-11-04",
                                    "group_by": ["line"]}},
                          "thong ke loi theo line hom nay")
check("no frame: no _frame_metrics key (old shape kept)",
      "_frame_metrics" not in _sp["params"], repr(_sp["params"].get("_frame_metrics")))
_ep = DecisionEngine().decide(_sp)
check("no frame: decide still invents no metric",
      _ep.get("metrics") is None and _ep.get("template_id") == "quality.defect_rate.line",
      repr((_ep.get("metrics"), _ep.get("template_id"))))

# ------------------------------------------------------- the plain plan really counts defects
# Prerequisite of the removal (brief item 2): the by-line plain template
# must return the right defect-count table for raw process-defect
# records, not the one empty row the old production-order grouping made.
_params, _ep = _run(_tk(chi_so=[]), "thong ke loi theo line hom nay")


def _rec(code, name, qty):
    return {"processDefect": {"defectQty": qty,
                               "workStation": {"process": {"line": {"code": code, "name": name}}}}}


_ROWS = [_rec("L1", "Line 1", 3), _rec("L1", "Line 1", 2), _rec("L2", "Line 2", 5)]
_out = Planner(None, None, maa.ApiDataAdapter())._response_phase([dict(r) for r in _ROWS], dict(_ep))
_by = {r.get("lineCode"): r.get("defect_count") for r in _out.get("data") or []}
check("plain by-line plan groups fake process-defect records by count",
      _by == {"L1": 5, "L2": 5}, repr(_out))

# ------------------------------------------------------- source: no defect_percent default left
_src = open(os.path.join(BACKEND, "app", "planner", "decision_engine.py"), encoding="utf-8").read()
check("source: decision_engine never assigns defect_percent as a default",
      'metrics = ["defect_percent"]' not in _src, "D1 assignment still present")

print("DAT \u2014 0 loi / %d ca" % CA[0] if not LOI else "HONG \u2014 %d loi / %d ca" % (len(LOI), CA[0]))
sys.exit(1 if LOI else 0)

