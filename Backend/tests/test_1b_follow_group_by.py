# -*- coding: utf-8 -*-
"""1B-G3: follow-up questions keep the previous grouping dimension, and a
question naming no dimension splits by line (H64). One shared function
serves the tool path and the legacy semantic path.
Cases a-m come from the task: a no dimension, empty context -> [line];
b follow-up, context [model] for production -> [model]; c follow-up,
context [symptom] for production (not allowed) -> [line]; d LLM gave
[symptom] for defect -> kept; e plan names a line -> nothing added;
f follow-up, context [month] -> [month]; g tool without line allowed ->
nothing added; h context [model] but no follow-up flag -> [line];
i detail listing -> nothing added; j object keys are generated from
tools.yaml common_args minus factory/from/to/top; k legacy path:
context [model] with entity from context -> [model], no context ->
[line]; l turn frame None / frame off -> follow-up False, no error;
m context [processType] for downtime -> [process] (alias).
Run: python tests/test_1b_follow_group_by.py (from Backend).
Last line "DAT — 0 loi / N ca"."""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import tool_selector as ts  # noqa: E402
from app.planner.semantic_resolver import SemanticResolver  # noqa: E402

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


def allowed(tool):
    return [str(x) for x in (ts.tool_by_name(tool) or {}).get("group_by") or []]


D = ts.default_dimensions
SAN = allowed("san_luong")
LOI_TOOL = allowed("loi")
DUNG = allowed("dung_may")
NO_LINE = allowed("nhap_kho")

check("a_no_dim_empty_ctx", D([], {}, SAN, [], False) == ["line"], str(D([], {}, SAN, [], False)))
check("b_follow_model", D([], {}, SAN, ["model"], True) == ["model"])
check("c_follow_symptom_not_allowed", D([], {}, SAN, ["symptom"], True) == ["line"])
check("d_llm_symptom_kept", D(["symptom"], {}, LOI_TOOL, [], False) == ["symptom"])
check("e_line_arg_blocks", D([], {"line": "CA01"}, SAN, [], False) == [])
check("e_model_arg_blocks", D([], {"model": "M1"}, SAN, [], False) == [])
check("e_equipment_arg_blocks", D([], {"equipment": "TMS-012-0001"}, DUNG, [], False) == [])
check("e_factory_arg_does_not_block", D([], {"factory": "TMS"}, SAN, [], False) == ["line"])
check("e_top_arg_does_not_block", D([], {"top": 5}, SAN, [], False) == ["line"])
check("f_follow_month", D([], {}, SAN, ["month"], True) == ["month"])
check("f_follow_all_allowed", D([], {}, SAN, ["model", "month"], True) == ["model", "month"])
check("g_no_line_allowed", D([], {}, NO_LINE, [], False) == [])
check("h_no_follow_flag", D([], {}, SAN, ["model"], False) == ["line"])
check("i_detail_blocks", D([], {"detail": True}, SAN, ["model"], True) == [])
check("m_alias_process_type", D([], {}, DUNG, ["processType"], True) == ["process"])
check("m_alias_process_kept", D(["processType"], {}, DUNG, [], False) == ["process"])

# j: object keys are generated from tools.yaml, not hand-written.
import yaml  # noqa: E402

with open(os.path.join(BACKEND, "app", "config", "tools.yaml"), encoding="utf-8") as _f:
    _doc = yaml.safe_load(_f) or {}
_expected = {str(k) for k in (_doc.get("common_args") or {})} - {"factory", "from", "to", "top"}
check("j_object_keys_from_yaml", ts.object_arg_keys() == _expected, str(ts.object_arg_keys()))
# d(B): process is an object key too (a named process reaches filters.processCode).
check("j_object_keys_value", _expected == {"line", "model", "equipment", "process"}, str(_expected))
_real_doc = ts._doc
ts._doc = lambda: {"common_args": {"factory": "x", "from": "x", "to": "x", "top": "x",
                                  "line": "x", "model": "x", "equipment": "x", "partner": "x"}}
try:
    check("j_generated_not_handwritten", D([], {"partner": "P1"}, SAN, [], False) == [])
finally:
    ts._doc = _real_doc

# Tool path: reconcile_with_text.
def _reconcile(khung, last_gb):
    plan = {"kind": "data", "tool": "san_luong", "entity": "production",
            "args": {"factory": "FAC01"}}
    if khung is not None:
        plan["khung"] = khung
    return ts.reconcile_with_text(plan, "san luong", {"last_group_by": last_gb})

check("l_no_frame_no_error", _reconcile(None, ["model"]).get("args", {}).get("group_by") == ["line"])
check("l_frame_off_no_inherit", _reconcile({"tham_chieu_cau_truoc": False}, ["model"]).get("args", {}).get("group_by") == ["line"])
check("tool_follow_up_inherits", _reconcile({"tham_chieu_cau_truoc": True}, ["model"]).get("args", {}).get("group_by") == ["model"])

# k: legacy path.
def _resolver_gb(text, saved):
    res = SemanticResolver().resolve({"user_input": text, "original_input": text, "context": {},
                                      "intent": {}, "_saved_context": saved})
    return (res.get("params") or {}).get("group_by")

check("k_legacy_follow_model", _resolver_gb("thang truoc thi sao", {"last_entity": "production", "last_group_by": ["model"]}) == ["model"],
      str(_resolver_gb("thang truoc thi sao", {"last_entity": "production", "last_group_by": ["model"]})))
check("k_legacy_follow_symptom_filtered", _resolver_gb("thang truoc thi sao", {"last_entity": "production", "last_group_by": ["symptom"]}) == ["line"])
_res = SemanticResolver().resolve({"user_input": "san luong", "original_input": "san luong", "context": {},
                                   "intent": {"raw_query": "san luong", "entity": "production"}})
check("k_legacy_no_context", (_res.get("params") or {}).get("group_by") == ["line"], str(_res.get("params")))

print("DAT — 0 loi / %d ca" % CA[0] if not LOI else "CO LOI — %d loi / %d ca" % (len(LOI), CA[0]))
sys.exit(1 if LOI else 0)
