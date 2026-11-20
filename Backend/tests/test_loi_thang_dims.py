# -*- coding: utf-8 -*-
"""KHOAN-LOI-THANG class test: a dimension the user explicitly named for a
defect / loss-time question over one calendar month must survive the
planner's semantic + decision stages (the stages Planner runs for every
/analyze turn), and a frame that already named its metrics must not be
overridden by the defect_percent default.

Class matrix, expectations stated from the business rule (not from any
existing suite). E300B: the semantic stage is now the schema plan (LLM output)
via to_semantic_plan, not the deleted regex resolver; this file locks that the
named dimension survives to_semantic_plan + DecisionEngine. Defect / loss-time x {process, line, model, machine} x
{vi, en, ko} over a single month -> the plan keeps that spatial dimension
(the month is a filter, not the grouping); explicitly "by month and
process" keeps both dimensions so the unsupported guard can name them;
a selector frame whose metrics are only defect_count stays a plain defect
plan (no computed defect_percent join), while the same shape without a
frame verdict gets no invented metric (metrics None) per GS E589(b):
DecisionEngine no longer defaults a defect plan to defect_percent
(E312-DECISION-ENGINE-XOA; cf. test_e312_de_xoa.py:153-155, 177-178).

HTTP-level coverage of the same class lives in the n9/b105 suites; this
file locks the planner-stage contract directly.
Run from Backend: python tests/test_loi_thang_dims.py"""
import os
import sys

os.environ.setdefault("DW_READ_ENABLED", "0")
os.environ.setdefault("REDIS_ENABLED", "false")
os.environ.setdefault("DATABASE_ENABLED", "false")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))

from app.planner.decision_engine import DecisionEngine  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402  # E302: dat khung_luot cho ca by-machine

fails = total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("FAIL ", name, "" if info is None else repr(info)[:300])


DEC = DecisionEngine()


def plan_for(question, group_by):
    # E300B (b): duong song thay SemanticResolver: phieu schema (dau ra cua LLM)
    # -> to_semantic_plan -> DecisionEngine. Chieu nhom trong phieu la dau vao
    # (LLM chon), test khoa viec no song sot qua decision stage, ky vong giu nguyen.
    sp = ts.to_semantic_plan({"kind": "data", "entity": "defect" if "loss" not in question and "dừng máy" not in question and "downtime" not in question else "loss_time",
                               "args": {"factory": "TMS", "from": "2026-03-01", "to": "2026-03-31",
                                        "group_by": list(group_by)}}, question)
    return DEC.decide(sp)


CASES = [
    ("tỷ lệ lỗi theo công đoạn TMS tháng 3/2026", "defect", "processType"),
    ("tỷ lệ lỗi theo line TMS tháng 3/2026", "defect", "line"),
    ("tỷ lệ lỗi theo model TMS tháng 3/2026", "defect", "model"),
    ("show the defect rate by process at TMS for March 2026", "defect", "processType"),
    ("show the defect rate by line at TMS for March 2026", "defect", "line"),
    ("show the defect rate by model at TMS for March 2026", "defect", "model"),
    ("TMS 2026년 3월 공정별 불량률 보여줘", "defect", "processType"),
    ("TMS 2026년 3월 라인별 불량률 보여줘", "defect", "line"),
    ("TMS 2026년 3월 모델별 불량률 보여줘", "defect", "model"),
    ("lỗi theo công đoạn TMS tháng 3/2026", "defect", "processType"),
    ("thời gian dừng máy theo máy TMS tháng 3/2026", "loss_time", "equipment"),
    ("downtime by machine at TMS for March 2026", "loss_time", "equipment"),
]
for q, ent, dim in CASES:
    p = plan_for(q, [dim])
    gb = p.get("group_by") or []
    check("%s -> %s keeps %s" % (ent, q[:28], dim),
          p.get("entity") == ent and dim in gb and gb != ["month"], (p.get("entity"), gb))

# Explicit month + process: both dimensions survive for the guard.
p = plan_for("tỷ lệ lỗi theo tháng và công đoạn TMS tháng 3/2026", ["month", "processType"])
check("explicit month+process keeps both", set(p.get("group_by") or []) == {"month", "processType"}, p.get("group_by"))

# By machine: equipment only (the month stays a filter).
p = plan_for("tỷ lệ lỗi theo máy TMS tháng 3/2026", ["equipment"])
check("defect by machine keeps equipment only", (p.get("group_by") or []) == ["equipment"], p.get("group_by"))

# Frame verdict: defect_count only -> no defect_percent override.
base = {"raw_query": "top defects by line in March", "entity": "defect", "intent": "statistic",
        "_from_schema": True,
        "params": {"group_by": ["line"], "factoryCode": "TMS",
                   "time_range": {"from": "2026-03-01", "to": "2026-03-31"}}}
import copy
p1 = DEC.decide({**copy.deepcopy(base), "params": {**base["params"], "_frame_metrics": ["defect_count"]}})
check("frame defect_count verdict stands", p1.get("metrics") in (None, [], ["defect_count"]), p1.get("metrics"))
p2 = DEC.decide(copy.deepcopy(base))
# GS E589(b): no frame verdict -> decide invents no metric (metrics None).
check("no frame verdict -> metrics None", p2.get("metrics") is None, p2.get("metrics"))

print("%d/%d ca dung" % (total - fails, total))
raise SystemExit(1 if fails else 0)
