# -*- coding: utf-8 -*-
"""E312/E554: hoi_sau selection is ticket-first.

_rule_tool_params for tool hoi_sau must build the plan from the LLM ticket
(plan args + turn frame) and the context only, never from the raw question:
the same ticket with different or empty question text yields the same plan.
Hand-written tickets below; expectations come from the brief, not from the
code under test. No Groq / MES / DB.

Run: python tests/test_e312_ts_hoisau_ticket.py (from Backend).
"""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


def check(name, cond, extra=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)


SEP_2026 = {"kieu": "ky_lich", "nguyen_van": "th\u00e1ng 9/2026", "don_vi": "thang"}


def ticket(items=(), chi_so=None, tg=None, factory="FAC01", args_chi_so=None, args_line=None):
    frame = {"doi_tuong": [{"loai": kind, "nguyen_van": phrase} for kind, phrase in items]}
    if chi_so:
        frame["chi_so"] = list(chi_so)
    if tg:
        frame["thoi_gian"] = tg
    args = {}
    if factory:
        args["factory"] = factory
    if args_chi_so:
        args["chi_so"] = args_chi_so
    if args_line:
        args["line"] = args_line
    return {"kind": "data", "tool": "hoi_sau", "entity": "root_cause", "args": args, "khung": frame}


def rule(plan, text="", ctx=None):
    return ts._rule_tool_params(plan, text, ctx or {})


# 1. A line item on the ticket resolves to that line; the frame metric
#    defect_count is the defect chi_so; the frame period is the plan period.
p = rule(ticket(items=(("line", "CA01"),), chi_so=["defect_count"], tg=SEP_2026),
         "why did defects rise?")
a = (p or {}).get("args") or {}
check("1 line item CA01 -> line CA01, no missing", a.get("line") == "CA01" and not p.get("missing"), str(p))
check("1 frame defect_count -> chi_so loi", a.get("chi_so") == "loi", str(a))
check("1 frame period Sep 2026 -> from/to", (a.get("from"), a.get("to")) == ("2026-09-01", "2026-09-30"), str(a))

# 2. Invariance: one ticket, any question text (empty, unrelated, or naming
#    other objects) -> the identical plan.
p0 = rule(ticket(items=(("line", "CA01"), ("model", "10109-CA0")), chi_so=["defect_count"], tg=SEP_2026),
          "why did defects on line CA01 rise in September 2026?")
for text in ("", "unrelated words", "why did defects on line ZZ99 model QQ1 rise?",
             "v\u00ec sao l\u1ed7i line FC01 t\u0103ng"):
    p = rule(ticket(items=(("line", "CA01"), ("model", "10109-CA0")), chi_so=["defect_count"], tg=SEP_2026), text)
    check("2 invariance for text %r" % text[:24], p == p0, str(p))
a = (p0 or {}).get("args") or {}
check("2 model item -> model 10109-CA0", a.get("model") == "10109-CA0", str(a))

# 3. No line on the ticket and none in context, but the ticket states a
#    period -> H64 (docs/kho-du-lieu-MES.md line 146): a question with a
#    period naming no line/model/machine is answered for the whole factory
#    split by line, with NO ask-back. After f3382603 the ticket plan carries
#    no 'missing' here; the factory and the period are kept, no line chosen.
p = rule(ticket(chi_so=["defect_count"], tg=SEP_2026), "why did defects rise?")
a = (p or {}).get("args") or {}
check("3 no line + period -> H64 whole factory, no missing", p and not p.get("missing")
      and "line" not in a and a.get("factory") == "FAC01"
      and (a.get("from"), a.get("to")) == ("2026-09-01", "2026-09-30"), str(p))

# 4. Two line items -> ask back with both as options, no line chosen.
p = rule(ticket(items=(("line", "FC01"), ("line", "FC02")), chi_so=["defect_count"]), "why?")
check("4 two lines -> missing + options", p and p.get("missing") == ["line"]
      and p.get("line_options") == ["FC01", "FC02"], str(p))

# 5. A bare numeric line item is a stated line code.
p = rule(ticket(items=(("line", "3"),), chi_so=["defect_count"]), "why?")
check("5 line item '3' -> line 3", (p.get("args") or {}).get("line") == "3" and not p.get("missing"), str(p))

# 6. A line name phrase the catalogue cannot resolve names no line.
#    CAN-S2 (GS E667): the user DID name a line, so H64 does not apply and the
#    ask-back expectation is kept even though the current plan returns the
#    whole factory; if that is an app bug it is S2/GS to settle, not this test.
p = rule(ticket(items=(("line", "rotor a"),), chi_so=["defect_count"]), "why?")
check("6 unresolved line name -> missing [line]", p and p.get("missing") == ["line"], str(p))

# 7. chi_so sources: plan args win; a downtime frame metric means dung.
p = rule(ticket(items=(("line", "CA01"),), args_chi_so="dung"), "why?")
check("7 args chi_so dung kept", (p.get("args") or {}).get("chi_so") == "dung", str(p))
p = rule(ticket(items=(("line", "CA01"),), chi_so=["downtime_hours"]), "why?")
check("7 frame downtime_hours -> chi_so dung", (p.get("args") or {}).get("chi_so") == "dung", str(p))

# 8. The screen's top machine gives its line only when the frame names
#    that machine and the factories agree.
TOP = {"loai": "equipment", "ma": "TMS-022-0001", "line": "MO01", "nha_may": "TMS"}
ctx = {"doi_tuong_top": TOP, "last_time_from": "2026-07-01", "last_time_to": "2026-07-31"}
p = rule(ticket(items=(("may", "TMS-022-0001"),), chi_so=["downtime_hours"], factory="TMS"), "why?", ctx)
check("8 top machine named -> line MO01", (p.get("args") or {}).get("line") == "MO01" and not p.get("missing"), str(p))
p = rule(ticket(items=(("may", "TMS-022-0001"),), chi_so=["downtime_hours"], factory="FAC01"), "why?", ctx)
# CAN-S2 (GS E667): factory mismatch is not an H64 case (the named machine's
# line belongs to another factory) -> the ask-back expectation is kept.
check("8 factory mismatch -> missing [line]", p and p.get("missing") == ["line"], str(p))
p = rule(ticket(items=(("may", "TMS-024-0001"),), chi_so=["downtime_hours"], factory="TMS"), "why?", ctx)
# CAN-S2: a machine IS named (not the screen's top machine); H64 does not say
# whether this is a no-line case -> the ask-back expectation is kept.
check("8 other machine named -> missing [line]", p and p.get("missing") == ["line"], str(p))

# 9. Context lines: a single filtered line is used; two are asked back.
p = rule(ticket(chi_so=["defect_count"]), "why?", {"line_codes": ["CA01"]})
check("9 one ctx line -> line CA01", (p.get("args") or {}).get("line") == "CA01", str(p))
p = rule(ticket(chi_so=["defect_count"]), "why?", {"line_codes": ["CA01", "FC01"]})
check("9 two ctx lines -> missing + options", p and p.get("missing") == ["line"]
      and p.get("line_options") == ["CA01", "FC01"], str(p))

# 10. Real-case shape bct-LO05-B150 (recorded for S2 kho_ab): the ticket
#     carried defect_count, no object and no period. The ticket-first plan
#     keeps the defect chi_so and now asks back for the line.
#     CAN-S2: this shape states NO period, so the H64 clause (which is about
#     a question with a period) does not cover it -> expectation kept.
p = rule({"kind": "data", "tool": "hoi_sau", "entity": "root_cause", "args": {},
          "khung": {"chi_so": ["defect_count"], "doi_tuong": [], "thoi_gian": {"kieu": "khong_co"}}},
         "", {})
a = (p or {}).get("args") or {}
check("10 bct-LO05-B150 shape -> chi_so loi, missing [line], no invented period",
      a.get("chi_so") == "loi" and p.get("missing") == ["line"] and "from" not in a and "to" not in a, str(p))

# 11. Other tools are untouched by this branch.
check("11 non-hoi_sau tool -> None",
      ts._rule_tool_params({"kind": "data", "tool": "san_luong", "args": {}}, "why?", {}) is None)

print("%s \u2014 %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)

