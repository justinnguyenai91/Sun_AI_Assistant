# -*- coding: utf-8 -*-
"""GS E669: hoi_sau ask-back in _llm_hoi_sau_plan (ticket-first, E312).

Hand-written tickets; expectations come from the brief (GS E669, H64 at
docs/kho-du-lieu-MES.md line 146, E201), not from the code under test:
  1. The ticket names no line/machine and states a period -> H64: whole
     factory, NO ask-back.
  2. The ticket names a line the catalogue cannot resolve -> missing
     ['line'], with the context's filtered lines as line_options
     suggestions (E201).
  3. The ticket names a machine whose line belongs to another factory
     than the plan's -> missing ['line'].
  4. The line is settled but the stated time frame yields no period
     (kieu khong_co) -> missing ['period']; with no object at all and no
     period, the line is asked back first (missing ['line']).
  5. Two resolved lines -> missing ['line'] with both as options (kept).
Each branch runs with vi / en / ko question text: the plan must be the
same, because the raw question is never read (E312). No Groq / MES / DB.

Run: python tests/test_e669_hoisau_ask_back.py (from Backend).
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
NO_PERIOD = {"kieu": "khong_co"}
TEXTS = ("v\u00ec sao l\u1ed7i t\u0103ng?", "why did defects rise?",
         "\uC65C \uBD88\uB7C9\uC774 \uB298\uC5C8\uB098\uC694?")


def ticket(items=(), chi_so=None, tg=None, factory="FAC01"):
    frame = {"doi_tuong": [{"loai": kind, "nguyen_van": phrase} for kind, phrase in items]}
    if chi_so:
        frame["chi_so"] = list(chi_so)
    if tg:
        frame["thoi_gian"] = tg
    args = {}
    if factory:
        args["factory"] = factory
    return {"kind": "data", "tool": "hoi_sau", "entity": "root_cause", "args": args, "khung": frame}


def rule(plan, text="", ctx=None):
    return ts._rule_tool_params(plan, text, ctx or {})


# 1. H64: no line/machine named, period stated -> whole factory, no ask.
for text in TEXTS:
    p = rule(ticket(chi_so=["defect_count"], tg=SEP_2026), text)
    a = (p or {}).get("args") or {}
    check("1 H64 no named scope + period -> no missing %r" % text[:12],
          p and not p.get("missing") and "line" not in a and a.get("factory") == "FAC01"
          and (a.get("from"), a.get("to")) == ("2026-09-01", "2026-09-30"), str(p))

# 2. A named line the catalogue cannot resolve -> missing line + options.
for text in TEXTS:
    p = rule(ticket(items=(("line", "rotor a"),), chi_so=["defect_count"], tg=SEP_2026),
             text, {"line_codes": ["RA01", "CA01"]})
    a = (p or {}).get("args") or {}
    check("2 unresolved line name -> missing [line] + suggestions %r" % text[:12],
          p and p.get("missing") == ["line"] and p.get("line_options") == ["CA01", "RA01"]
          and "line" not in a, str(p))

# 3. The named machine's line belongs to another factory -> missing line.
TOP = {"loai": "equipment", "ma": "TMS-022-0001", "line": "MO01", "nha_may": "TMS"}
CTX_TOP = {"doi_tuong_top": TOP, "last_time_from": "2026-07-01", "last_time_to": "2026-07-31"}
for text in TEXTS:
    p = rule(ticket(items=(("may", "TMS-022-0001"),), chi_so=["downtime_hours"], factory="FAC01"),
             text, CTX_TOP)
    check("3 machine of another factory -> missing [line] %r" % text[:12],
          p and p.get("missing") == ["line"], str(p))

# 4. Line settled, stated time frame yields no period -> missing period.
for text in TEXTS:
    p = rule(ticket(items=(("line", "CA01"),), chi_so=["defect_count"], tg=NO_PERIOD), text)
    a = (p or {}).get("args") or {}
    check("4 line settled + no period -> missing [period] %r" % text[:12],
          p and p.get("missing") == ["period"] and a.get("line") == "CA01"
          and "from" not in a and "to" not in a, str(p))

# 4b. No object and no period (bct-LO05-B150 shape): the line is asked
#     back first, no period is invented.
p = rule({"kind": "data", "tool": "hoi_sau", "entity": "root_cause", "args": {},
          "khung": {"chi_so": ["defect_count"], "doi_tuong": [], "thoi_gian": {"kieu": "khong_co"}}},
         "", {})
a = (p or {}).get("args") or {}
check("4b no object + no period -> missing [line], no invented period",
      a.get("chi_so") == "loi" and p.get("missing") == ["line"] and "from" not in a and "to" not in a, str(p))

# 5. Two resolved lines -> ask back with both as options, no line chosen.
p = rule(ticket(items=(("line", "FC01"), ("line", "FC02")), chi_so=["defect_count"], tg=SEP_2026),
         "why?")
a = (p or {}).get("args") or {}
check("5 two resolved lines -> missing [line] + options, kept",
      p and p.get("missing") == ["line"] and p.get("line_options") == ["FC01", "FC02"]
      and "line" not in a, str(p))

print("%s \u2014 %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
