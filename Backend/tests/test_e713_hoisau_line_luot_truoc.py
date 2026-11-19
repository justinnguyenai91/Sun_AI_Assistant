# -*- coding: utf-8 -*-
"""E713: hoi_sau inherits a line only from the immediately previous turn.

_llm_hoi_sau_plan must never split a bare context line string into its
characters (E713: 'LINE STATOR' became the letters A,E,I,L,N,O,R,S,T and
the plan asked back with missing ['line']), and must never inherit a line
from a turn older than the immediately previous one. Fake tickets and
contexts below; expectations come from the brief, not from the code under
test. No Groq / MES / DB.

Run: python tests/test_e713_hoisau_line_luot_truoc.py (from Backend).
"""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import tool_selector as ts  # noqa: E402
from app.planner import context_manager as cm  # noqa: E402

fails = 0
total = 0


def check(name, cond, extra=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)


def ticket(items=(), chi_so=None, factory="FAC01"):
    frame = {"doi_tuong": [{"loai": kind, "nguyen_van": phrase} for kind, phrase in items]}
    if chi_so:
        frame["chi_so"] = list(chi_so)
    args = {}
    if factory:
        args["factory"] = factory
    return {"kind": "data", "tool": "hoi_sau", "entity": "root_cause", "args": args, "khung": frame}


def rule(plan, text="", ctx=None):
    return ts._rule_tool_params(plan, text, ctx or {})


def data_turn(tool="dem_serial"):
    return {"answer": {"turn_record": {"question_type": "data", "tool": tool, "rows": 12}}}


def symptom_turn():
    return {"answer": {"turn_record": {"question_type": "about_result"}}}


# (i) A bare string context line is one line, never its characters.
p = rule(ticket(chi_so=["defect_count"]), "vì sao lỗi nhiều vậy?", {"line_codes": "LINE STATOR"})
a = (p or {}).get("args") or {}
check("(i) string line -> line LINE STATOR, no ask-back",
      a.get("line") == "LINE STATOR" and not p.get("missing") and not p.get("line_options"), str(p))

# (ii) A list of two context lines asks back with the correct name options.
p = rule(ticket(chi_so=["defect_count"]), "why did defects rise so much?",
         {"line_codes": ["CA01", "FC01"]})
check("(ii) two ctx lines -> missing + options",
      p and p.get("missing") == ["line"] and p.get("line_options") == ["CA01", "FC01"], str(p))

# (iii) The immediately previous turn is a data turn with line CA01.
ctx = {"history": [data_turn()], "line_codes": ["CA01"]}
p = rule(ticket(chi_so=["defect_count"]), "\uc65c \ubd88\ub7c9\uc774 \uc774\ub807\uac8c \ub9ce\uc9c0?", ctx)
a = (p or {}).get("args") or {}
check("(iii) previous data turn line CA01 inherited",
      a.get("line") == "CA01" and not p.get("missing"), str(p))

# (iv) The previous turn has no line; an older turn's line is not inherited.
# The stale string line and the old top machine stay untouched: factory scope.
ctx = {"history": [data_turn(), symptom_turn()],
       "line_codes": "LINE STATOR",
       "doi_tuong_top": {"loai": "equipment", "ma": "TMS-022-0001", "line": "LINE STATOR", "nha_may": "FAC01"}}
p = rule(ticket(chi_so=["defect_count"]), "vì sao lỗi X nhiều vậy?", ctx)
a = (p or {}).get("args") or {}
check("(iv) previous turn no line + older line ignored -> factory scope",
      "line" not in a and not p.get("missing") and not p.get("line_options")
      and a.get("factory") == "FAC01", str(p))

# (v) An explicit line on the ticket wins.
p = rule(ticket(items=(("line", "CA01"),), chi_so=["defect_count"]),
         "why did line CA01 have so many defects?")
a = (p or {}).get("args") or {}
check("(v) ticket line CA01 -> line CA01",
      a.get("line") == "CA01" and not p.get("missing"), str(p))

# (vi) The previous turn is a data turn with no line: no line, no ask-back.
ctx = {"history": [data_turn()], "line_codes": []}
p = rule(ticket(chi_so=["defect_count"]), "vì sao lỗi nhiều vậy?", ctx)
a = (p or {}).get("args") or {}
check("(vi) previous data turn no line -> factory scope",
      "line" not in a and not p.get("missing") and not p.get("line_options"), str(p))

# (vii) A bare string line stored in the DB/cache becomes one line in the
# context dict built by context_manager (the source, not the readers).
check("(vii) helper: string -> [string], list/tuple -> list, other -> []",
      cm._line_codes_list("LINE01") == ["LINE01"]
      and cm._line_codes_list(("LINE01", "CA01")) == ["LINE01", "CA01"]
      and cm._line_codes_list(None) == [] and cm._line_codes_list(7) == [])
_filled = cm.fill_from_data_topic({"line_codes": "", "data_topic": {"line_codes": "LINE01"}})
check("(vii) topic fill: string line in topic -> dict line_codes ['LINE01']",
      _filled.get("line_codes") == ["LINE01"], str(_filled))
check("(vii) topic copy: string line in stored topic -> ['LINE01']",
      cm._copy_data_topic({"line_codes": "LINE01"}).get("line_codes") == ["LINE01"])

# (viii) The old hoi_sau plan and _reason_about_table get ['LINE01'], not
# ['L', 'I', ...], through a context dict built by context_manager — the
# list is never hand-written here.
_ctx8 = {"line_codes": cm._line_codes_list("LINE01")}
_p8 = ts.hoi_sau_plan("vì sao lỗi tăng vậy?", _ctx8)
check("(viii) hoi_sau_plan cu nhan ['LINE01'] -> line LINE01",
      _p8 and _p8.get("args", {}).get("line") == "LINE01" and not _p8.get("line_options"), str(_p8))
_loi_turn = {"answer": {"turn_record": {"question_type": "data", "tool": "loi", "factory": "FAC01",
                                         "period": {"from": "2026-11-02", "to": "2026-11-02"}, "rows": 7}}}
_r8 = ts._reason_about_table({"kind": "about_result", "khung": {"y_dinh": "tim_nguyen_nhan"}},
                              "why so many defects?", dict(_ctx8, history=[_loi_turn]))
check("(viii) _reason_about_table nhan ['LINE01'] -> line LINE01",
      _r8 and _r8.get("args", {}).get("line") == "LINE01" and not _r8.get("line_options"), str(_r8))

if fails == 0:
    print("DAT — 0 loi / %d ca" % total)
else:
    print("HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
