# -*- coding: utf-8 -*-
"""CT1411 L3 'cung ky' (KHOAN-SUA-CT1411-L3-CUNGKY-V1, GS E367).

Expectations come from the task brief, not from the product code:
A. The REAL built prompt (prompt_build.build_system_prompt) must carry
   - the new R3.8 rule: a phrase that only points back to the previous
     turn's period (no period of its own) is thoi_gian khong_co +
     tham_chieu cau_truoc, so the previous period is kept;
   - the anchored contrast: a phrase anchored to the year before names
     its own period and is NOT covered by that rule;
   - the khong_co ontology examples: a Vietnamese first example (output
     by shift, a different metric/subject than the measured turn) plus
     English and Korean contrast examples;
   - one year-before contrast example on ky_lich (don_vi nam, vi_tri
     truoc), the kind the root time engine resolves that phrase to
     (time_expressions.find -> last_year on the root).
B. A hand-written ticket (thoi_gian khong_co + tham_chieu cau_truoc)
   for the L3 follow-up, after L1 (today) and L2, must inherit the L1
   period through the selector: _rule_tool_params does not handle the
   defect tool (returns None), so select() falls through to
   reconcile_with_text, whose args from/to must equal the L1 period
   (today). The khong_ro twin ticket must NOT inherit (ask back).

Run: python tests/test_ct1411_cungky_prompt.py (from the Backend directory).
"""
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(TESTS_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.dw import gio_vn  # noqa: E402
from app.planner import prompt_build as pb  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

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


# --- A. the real built prompt ----------------------------------------------
prompt = pb.build_system_prompt()
check("A1 new rule: back-reference phrase states no new period",
      "points back to the period of the previous turn" in prompt
      and "states no new period" in prompt)
check("A2 new rule: khong_co + cau_truoc, previous period kept",
      "set `thoi_gian` to `khong_co` and `tham_chieu` to `cau_truoc`" in prompt
      and "the previous turn's period is kept" in prompt)
check("A3 new rule carries the vi/en/ko back-reference phrases",
      "'same period'" in prompt and "'cung ky'" in prompt and "'같은 기간'" in prompt)
check("A4 anchored contrast: year-before phrases name their own period",
      "'same period last year'" in prompt and "'cung ky nam truoc'" in prompt
      and "'작년 같은 기간'" in prompt and "names its own period" in prompt)
time_text = pb.time_examples_text()
check("A5 khong_co first (vi) example is in the real prompt",
      'sản lượng theo ca cùng kỳ -> {"kieu": "khong_co", "nguyen_van": "cùng kỳ"}' in prompt)
check("A6 khong_co contrast en example is in the real prompt",
      'output by shift for the same period -> {"kieu": "khong_co", "nguyen_van": "the same period"}' in prompt)
check("A7 khong_co contrast ko example is in the real prompt",
      '교대별 생산량 같은 기간 -> {"kieu": "khong_co", "nguyen_van": "같은 기간"}' in prompt)
check("A8 en/ko examples sit in the Contrast examples block",
      "Contrast examples:" in time_text
      and time_text.find('"kieu": "khong_co", "nguyen_van": "the same period"') > time_text.find("Contrast examples:")
      and time_text.find('"kieu": "khong_co", "nguyen_van": "같은 기간"') > time_text.find("Contrast examples:"))
check("A9 year-before contrast on ky_lich (nam/truoc) is in the real prompt",
      'sản lượng theo ca cùng kỳ năm trước -> {"kieu": "ky_lich", "nguyen_van": "cùng kỳ năm trước", "don_vi": "nam", "vi_tri": "truoc"}' in prompt)
stats = pb.section_stats()
check("A10 parameters section stays inside its budget",
      not stats["parameters"]["over_budget"], str(stats["parameters"]))
check("A11 time_examples section stays inside its budget",
      not stats["time_examples"]["over_budget"], str(stats["time_examples"]))

# --- B. hand-written ticket inherits the L1 period --------------------------
today = gio_vn.hom_nay().isoformat()
frame_l1 = {"kieu": "ky_lich", "nguyen_van": "hôm nay", "don_vi": "ngay", "vi_tri": "nay"}
history = [
    {"question": "L1", "answer": {"turn_record": {"question_type": "data", "period": {"kind": "ky_lich", "from": today, "to": today, "frame": frame_l1, "inherited": False}}}},
    {"question": "L2", "answer": {"turn_record": {"question_type": "data", "period": {"kind": "ky_lich", "from": today, "to": today, "frame": frame_l1, "inherited": False}}}},
]
ctx = {"history": history, "last_time_from": today, "last_time_to": today}


def run_ticket(tg):
    plan = {"kind": "data", "tool": "loi", "entity": "defect",
            "args": {"factory": "DJVN", "group_by": ["line"]},
            "khung": {"loai_cau": "data", "thoi_gian": dict(tg), "tham_chieu_cau_truoc": True}}
    tok_k = ts._khung_luot.set({"loai_cau": "data", "thoi_gian": dict(tg), "tham_chieu_cau_truoc": True})
    tok_t = ts._thoi_gian_luot.set(dict(tg))
    try:
        rule = ts._rule_tool_params(dict(plan, args=dict(plan["args"])), "L3", ctx)
        out = ts.reconcile_with_text(plan, "tỷ lệ lỗi theo line cùng kỳ", ctx)
        return rule, out
    finally:
        ts._khung_luot.reset(tok_k)
        ts._thoi_gian_luot.reset(tok_t)


rule, out = run_ticket({"kieu": "khong_co"})
check("B1 _rule_tool_params does not handle the defect tool (None -> reconcile path)",
      rule is None, str(rule))
check("B2 khong_co + cau_truoc inherits the L1 period (today)",
      (out.get("args") or {}).get("from") == today and (out.get("args") or {}).get("to") == today,
      str(out.get("args")))
check("B3 the inherited plan keeps the defect-by-line request",
      out.get("tool") == "loi" and (out.get("args") or {}).get("group_by") == ["line"],
      str(out.get("args")))

rule2, out2 = run_ticket({"kieu": "khong_ro", "nguyen_van": "cùng kỳ"})
check("B4 khong_ro twin does NOT inherit (no from/to, ask back)",
      not (out2.get("args") or {}).get("from") and not (out2.get("args") or {}).get("to")
      and isinstance(out2.get("time_result"), dict) and bool(out2["time_result"].get("hoi_lai")),
      str(out2.get("args")) + " / " + str(out2.get("time_result")))

print("DAT — 0 loi / %d ca" % cases if not fails else "HONG — %d loi / %d ca" % (fails, cases))
sys.exit(1 if fails else 0)
