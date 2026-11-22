# -*- coding: utf-8 -*-
"""E989: _aggregate_plan follows any declared group_by dimension.

Law (from the brief, not from product code): a same-tool answered turn
whose record carries no group_by must not ask for the machine again just
because the tool declares a group_by list in tools.yaml. The declared
list is the dimensions the tool may group by, read from the config; it
is not the breakdown that turn recorded. No dimension name is hard-coded
here: the fix drops the declared-list condition instead of listing
line/shift, so a new dimension added to tools.yaml works the same way.

Zero Groq / MES / DB / Redis: fake groq_keys via the fallback stub, like
test_1b_ask_back_unclear. Cases go through ts._validate (the select /
reconcile path), plus two direct _aggregate_plan checks.
Run: python tests/test_e989_aggregate_any_dim.py (from Backend).
Last line "Passed: <passed>/<total>".
"""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu-e989", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "GROQ_API_KEYS": "gsk_fake_e989",
})
for k in ("ONE_BRAIN", "CONTEXT_TURNS", "CONTEXT_TOKEN_CAP", "HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN"):
    os.environ.pop(k, None)

from _groq_keys_fallback import install_if_missing as _gk_fallback  # noqa: E402
_gk_fallback()
from app.planner import tool_selector as ts  # noqa: E402
from app.planner import turn_record as tr  # noqa: E402

LOI = []
CA = [0]
TODAY = tr.today_vn()
CTX = {"factory_code": "FAC01"}


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


def turn(question, qtype, rows=None, day=None, tool=None, group_by=None):
    rec = {"question_type": qtype}
    if rows is not None:
        rec["rows"] = rows
    if day is not None:
        rec["day"] = day
    if tool is not None:
        rec["tool"] = tool
    if group_by is not None:
        rec["group_by"] = group_by
    return {"question": question, "answer": {"turn_record": rec}}


def _data(missing, ctx, frame, question=""):
    return ts._validate({"kind": "data", "tool": "dem_serial", "args": {"factory": "FAC01"}, "missing": missing},
                        ctx, frame, question) or {}


# (a) Same-tool answered turn, record carries no group_by: no ask-back.
_ctx_ds = dict(CTX, history=[{"question": "q", "answer": {"turn_record": {"question_type": "data", "tool": "dem_serial"}}}])
_p = _data(["may"], _ctx_ds, {"doi_tuong": [], "tham_chieu_cau_truoc": True}, "s\u1ed1 serial m\u00e0")
check("a_flagged_same_tool_no_recorded_group_by", "may" not in (_p.get("missing") or []), str(_p))
_p = _data(["may"], _ctx_ds, {"loai_cau": "data", "chi_so": ["so_serial"]}, "s\u1ed1 serial m\u00e0")
check("a_unflagged_same_tool_no_recorded_group_by", "may" not in (_p.get("missing") or []), str(_p))
_hist_f = [turn("so serial cho tung line hom nay", "data", rows=5, day=TODAY, tool="dem_serial")]
_fr_f = {"loai_cau": "data", "chi_so": ["so_serial"], "chieu": [], "doi_tuong": [],
         "tham_chieu_cau_truoc": True, "thoi_gian": {"kieu": "khong_co"}}
_p = ts._validate({"kind": "clarify", "tool": "dem_serial", "args": {}, "missing": ["doi_tuong"]},
                  {"factory_code": "FAC01", "history": _hist_f}, _fr_f, "s\u1ed1 serial m\u00e0") or {}
check("a_fragment_followup_named_tool_is_data", _p.get("kind") == "data" and _p.get("tool") == "dem_serial"
      and not _p.get("missing"), str(_p))

# (b) 6314caaa kept: a breakdown of ANOTHER tool is not inherited.
_ctx_other = dict(CTX, history=[turn("q", "data", tool="san_luong", group_by=["line"])])
_p = _data(["may"], _ctx_other, {"doi_tuong": [], "tham_chieu_cau_truoc": True}, "bao nhi\u00eau serial")
check("b_other_tool_breakdown_asks_machine", _p.get("missing") == ["may"], str(_p))
_p = _data(["may"], _ctx_other, {"doi_tuong": [], "tham_chieu_cau_truoc": True}, "c\u00f2n s\u1ed1 serial th\u00ec sao?")
check("b_other_tool_breakdown_with_marker_continues", "may" not in (_p.get("missing") or []), str(_p))

# (c) Recorded group_by still takes the old path, for any dimension.
for _dim in ("line", "shift"):
    _ctx_gb = dict(CTX, history=[turn("q", "data", tool="dem_serial", group_by=[_dim])])
    _p = _data(["may"], _ctx_gb, {"doi_tuong": [], "tham_chieu_cau_truoc": True}, "s\u1ed1 serial m\u00e0")
    check("c_recorded_group_by_%s_followup" % _dim, "may" not in (_p.get("missing") or []), str(_p))
_ctx_gb = dict(CTX, history=[turn("q", "data", tool="dem_serial", group_by=["line"])])
_p = _data(["may"], _ctx_gb, {"doi_tuong": []}, "bao nhi\u00eau serial")
check("c_recorded_group_by_unflagged_asks", _p.get("missing") == ["may"], str(_p))

# (d) Direct _aggregate_plan: same tool without a recorded breakdown is
# an aggregate; another tool without one is not.
_fr = {"doi_tuong": [], "tham_chieu_cau_truoc": True}
check("d_direct_same_tool", ts._aggregate_plan({}, _fr, _ctx_ds, "dem_serial", "s\u1ed1 serial m\u00e0") is True, "")
_ctx_san = dict(CTX, history=[{"question": "q", "answer": {"turn_record": {"question_type": "data", "tool": "san_luong"}}}])
check("d_direct_other_tool", ts._aggregate_plan({}, _fr, _ctx_san, "dem_serial", "s\u1ed1 serial m\u00e0") is False, "")

print("Passed: %d/%d" % (CA[0] - len(LOI), CA[0]))
sys.exit(1 if LOI else 0)
