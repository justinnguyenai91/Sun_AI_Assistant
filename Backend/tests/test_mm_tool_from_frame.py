# -*- coding: utf-8 -*-
"""KHOAN-MM-TRAN5-V3 (GS E298): a data ticket that names no tool but whose frame
metrics span several tools must still become a data plan.

Bug (S2 extraction, 16/11, root 1d210381 = fc7836e8 tree): on the failing turns of
s2_mm_tran5.yaml (v_mm4_en, v_mm4_ko, LAP 1 + LAP 3) the LLM ticket is always
loai_cau "du_lieu", cong_cu "" (empty), chi_so the full 4 keys
[defect_count, downtime_hours, oee, actual_production_qty], thieu [], chua_hieu [].
The LLM is right; the code drops the turn: ticket_adapter turns the empty tool
into missing ["topic"], and tool_selector._validate (the "if not t:" block) only
rescues an empty tool through _unique_metrics_tool, which names a tool only when
every metric belongs to ONE tool. Four metrics spanning four tools -> None ->
select_failure -> the app asks back.

Rule under test (expectations written from the brief, not from the code):
  - In _validate's "if not t:" block, when kind is data, the tool is empty, the
    frame carries >= 2 metric keys, EVERY key is in ontology.metrics and every
    key has a tool (metric -> tool by multi_metric's own law: the tools listing
    the key, preferring the one whose entity equals the key's ontology entity),
    the plan's tool is the tool of the FIRST key in frame order (the standing
    convention for multi-object frames: the ticket tool is the first metric's
    tool), and validation continues exactly as if the model had named it.
    plan_metrics then deactivates that chosen tool for a multi-object frame
    (E264) and runs each metric on its own tool.
  - No guessing: empty chi_so, a key outside ontology.metrics, or a frame whose
    keys are not all covered stays None. A single key stays with the old
    unique-metric rule. A ticket that names a tool, and clarify tickets, are
    unchanged.

On the root (fc7836e8) this suite is RED by design: R1/R2/C7/C8 fail with
plan None - that is the recorded evidence of the bug. It goes green in the
apply round, when the proposal in BAO-CAO-M3 (KHOAN-MM-TRAN5-V3) is applied to
tool_selector.py on the post-M1 tree.

Mutation the apply round must re-check: restoring "if not t: return None"
(the pre-fix block) makes R1, R2, C7, C8 red again.

Run (from Backend): python3 tests/test_mm_tool_from_frame.py
"""
import copy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})

import logging  # noqa: E402

logging.disable(logging.CRITICAL)

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:400],))


from app.planner import tool_selector as ts  # noqa: E402
from app.planner.multi_metric import plan_metrics  # noqa: E402
from app.planner.ticket_adapter import to_legacy_obj  # noqa: E402
from app.yaml_chat import nap_chat  # noqa: E402

with open(os.path.join(HERE, "..", "app", "config", "ontology.yaml"), encoding="utf-8") as f:
    ONTOLOGY = nap_chat(f)
TOOLS = ts.tools()
CTX = {"factory_code": "TMS"}
KEYS4 = ["defect_count", "downtime_hours", "oee", "actual_production_qty"]
RUNS4 = [("defect_count", "loi"), ("downtime_hours", "dung_may"),
         ("oee", "oee"), ("actual_production_qty", "san_luong")]


def _tg(nguyen_van):
    return {"kieu": "ky_lich", "nguyen_van": nguyen_van, "don_vi": "ngay", "vi_tri": "truoc",
            "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "", "nam_nguyen_van": "",
            "bat_dau": "", "ket_thuc": "", "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
            "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""}


def _ticket(keys, tg_text, tool=""):
    # The failing tickets exactly as S2 extracted them (fields the brief pins:
    # loai_cau, cong_cu, chi_so, thieu, chua_hieu), in the full ticket shape
    # the model emits; the period subframe is the real 'yesterday' shape.
    return {"loai_cau": "du_lieu", "cong_cu": tool, "chi_so": list(keys), "y_dinh": "",
            "nha_may": "", "nha_may_nguyen_van": "", "thoi_gian": _tg(tg_text),
            "doi_tuong": [], "pham_vi": [], "chia_theo": [],
            "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
            "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
            "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
            "tham_chieu": "khong", "thieu": [],
            "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}


def _plan(ticket, cau):
    obj = to_legacy_obj(copy.deepcopy(ticket))
    khung = obj.get("khung") if isinstance(obj.get("khung"), dict) else None
    plan = ts._validate(ts._factory_from_frame(obj, khung, cau), dict(CTX), khung, cau)
    return plan, khung


def _runs(khung, plan):
    pm = plan_metrics(khung, ONTOLOGY, TOOLS, chosen_tool=(plan or {}).get("tool"))
    return [(r["metric"], r["tool"]) for r in pm["runs"]], pm


def _real_case(name, cau, tg_text):
    plan, khung = _plan(_ticket(KEYS4, tg_text), cau)
    check(name + ": plan is data", isinstance(plan, dict) and plan.get("kind") == "data", plan)
    check(name + ": tool = first key's tool (loi)", isinstance(plan, dict) and plan.get("tool") == "loi", plan)
    check(name + ": entity defect, factory TMS, no missing",
          isinstance(plan, dict) and plan.get("entity") == "defect"
          and (plan.get("args") or {}).get("factory") == "TMS" and not plan.get("missing"), plan)
    runs, pm = _runs(khung, plan)
    check(name + ": plan_metrics 4 runs, one per metric on its own tool", runs == RUNS4, runs)
    check(name + ": plan_metrics no clarify, nothing unsupported",
          pm["clarify"] is None and pm["unsupported"] == [], pm)


# R1/R2: the two real failing tickets (S2 extraction, s2_mm_tran5.yaml).
_real_case("R1 v_mm4_en", "show me defects, downtime, OEE and output for TMS yesterday", "yesterday")
_real_case("R2 v_mm4_ko", "TMS \uc5b4\uc81c \ubd88\ub7c9, \ube44\uac00\ub3d9 \uc2dc\uac04, OEE, \uc0dd\uc0b0\ub7c9 \ubcf4\uc5ec\uc918", "\uc5b4\uc81c")

# C1: no metric keys -> no guessing, stays unusable.
plan, _ = _plan(_ticket([], "yesterday"), "show me for TMS yesterday")
check("C1 empty chi_so -> None", plan is None, plan)

# C2: one key outside ontology.metrics -> None.
plan, _ = _plan(_ticket(["chi_so_khong_co_trong_ontology"], "yesterday"), "show me xyz for TMS yesterday")
check("C2 unknown key -> None", plan is None, plan)

# C3: the real 4 keys plus one unknown key -> still None (not all covered).
plan, _ = _plan(_ticket(KEYS4 + ["chi_so_khong_co_trong_ontology"], "yesterday"),
                "show me defects, downtime, OEE and output for TMS yesterday")
check("C3 4 real keys + 1 unknown -> None", plan is None, plan)

# C4: a single known key with no named tool stays with the old rule -> None.
plan, _ = _plan(_ticket(["defect_count"], "yesterday"), "defects for TMS yesterday")
check("C4 single key, no tool -> None (>= 2 keys required)", plan is None, plan)

# C5: a ticket that names its tool is unchanged.
plan, khung = _plan(_ticket(KEYS4, "yesterday", tool="san_luong"),
                    "show me defects, downtime, OEE and output for TMS yesterday")
check("C5 named tool san_luong -> data plan for san_luong",
      isinstance(plan, dict) and plan.get("kind") == "data" and plan.get("tool") == "san_luong"
      and plan.get("entity") == "production", plan)
runs, pm = _runs(khung, plan)
check("C5 plan_metrics still 4 runs", runs == RUNS4 and pm["clarify"] is None, runs)

# C6: a clarify ticket keeps its topic ask-back.
cl = _ticket([], "")
cl["loai_cau"] = "hoi_lai"
cl["thieu"] = ["chu_de"]
plan, _ = _plan(cl, "")
check("C6 clarify ticket -> clarify topic", plan == {"kind": "clarify", "missing": ["topic"]}, plan)

# C7: the law is general, not fitted to the 4-key frame: two keys, oee first.
plan, khung = _plan(_ticket(["oee", "defect_count"], "yesterday"), "OEE and defects for TMS yesterday")
check("C7 [oee, defect_count] no tool -> data, tool oee",
      isinstance(plan, dict) and plan.get("kind") == "data" and plan.get("tool") == "oee", plan)
runs, pm = _runs(khung, plan)
check("C7 plan_metrics 2 runs on own tools",
      runs == [("oee", "oee"), ("defect_count", "loi")] and pm["clarify"] is None, runs)

# C8: frame order decides: production key first -> san_luong.
plan, khung = _plan(_ticket(["actual_production_qty", "defect_count"], "yesterday"),
                    "output and defects for TMS yesterday")
check("C8 [actual, defect] no tool -> data, tool san_luong",
      isinstance(plan, dict) and plan.get("kind") == "data" and plan.get("tool") == "san_luong", plan)
runs, pm = _runs(khung, plan)
check("C8 plan_metrics 2 runs on own tools",
      runs == [("actual_production_qty", "san_luong"), ("defect_count", "loi")] and pm["clarify"] is None, runs)

print("%s \u2014 %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
