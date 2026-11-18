# -*- coding: utf-8 -*-
"""K4-E4 inherited scope (GS E509/E510): E4 flips a data ticket to
about_result only when the period / factory it compares with the prior
table were stated by the ticket itself. A period or factory filled in by
inheritance (saved context, prior frame kind, session factory) carries
the structural mark plan['_inherited']; route_plan_by_prior_table reads
the mark and keeps the data route with reason 'inherited_scope'.

Pure cases: hand tickets and hand tables only (0 LLM, 0 MES). Language
shows up only in the note sentence of each group (vi / en / ko); every
ticket is hand-built. Expectations come from the assignment text, not
from product tables.

Run: python tests/test_k4_e4_inherited_scope.py (from Backend).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.planner import tool_selector as ts

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# Hand table: production by line, August 2026, TMS. Own numbers: the
# hand-computed top attainment is 87.0.
COLUMNS = ["lineCode", "lineName", "totalPlanQty", "totalActualQty", "plan_attainment_percent"]
ROWS = [
    {"lineCode": "MO01", "lineName": "MO01", "totalPlanQty": 900, "totalActualQty": 576,
     "plan_attainment_percent": 64.0},
    {"lineCode": "CA01", "lineName": "CA01", "totalPlanQty": 900, "totalActualQty": 783,
     "plan_attainment_percent": 87.0},
]
CTX = {"factory_code": "TMS", "last_entity": "production",
       "last_time_from": "2026-08-01", "last_time_to": "2026-08-31", "last_group_by": ["line"]}
AUG = ("2026-08-01", "2026-08-31")
SEP = ("2026-09-01", "2026-09-30")
TODAY = "2026-11-17"
METRIC = "plan_attainment_percent"

NOTE_INHERITED = {"vi": "Ky va nha may chi trung bang vi ke thua tu cau truoc.",
                  "en": "The period and factory match the table only by inheritance.",
                  "ko": "\uae30\uac04\uacfc \uacf5\uc7a5\uc740 \uc774\uc804 \uc9c8\ubb38\uc5d0\uc11c \uc0c1\uc18d\ub418\uc5c8\uc2b5\ub2c8\ub2e4."}
NOTE_STATED = {"vi": "Phieu tu neu ky va nha may trung bang nen bang cu tra loi duoc.",
               "en": "The ticket itself states the table period and factory, so the table answers.",
               "ko": "\ud2f0\ucf13\uc774 \ud45c\uc758 \uae30\uac04\uacfc \uacf5\uc7a5\uc744 \uc9c1\uc811 \uba85\uc2dc\ud569\ub2c8\ub2e4."}
NOTE_DIFFERS = {"vi": "Phieu tu neu ky khac bang nen phai truy van lai.",
                "en": "The ticket states a different period, so it must be re-queried.",
                "ko": "\ud2f0\ucf13\uc774 \ub2e4\ub978 \uae30\uac04\uc744 \uba85\uc2dc\ud558\ubbc0\ub85c \ub2e4\uc2dc \uc870\ud68c\ud569\ub2c8\ub2e4."}


def _data_ticket(inherited=None, period=AUG, factory="TMS"):
    plan = {"kind": "data", "tool": "san_luong", "entity": "production",
            "args": {"factory": factory, "group_by": ["line"], "from": period[0], "to": period[1]},
            "khung": {"chi_so": [METRIC], "tham_chieu_cau_truoc": True,
                      "thoi_gian": {"from": period[0], "to": period[1]}}}
    if inherited is not None:
        plan["_inherited"] = dict(inherited)
    return plan


def _about_ticket(factory_span=None, period=None):
    khung = {}
    if factory_span is not None:
        khung["nha_may_nguyen_van"] = factory_span
    if period is not None:
        khung["thoi_gian"] = {"from": period[0], "to": period[1]}
    return {"kind": "about_result", "khung": khung}


def main():
    route = ts.route_plan_by_prior_table
    for note in (NOTE_INHERITED, NOTE_STATED, NOTE_DIFFERS):
        check("note has a vi/en/ko sentence", all(isinstance(v, str) and v for v in note.values()))
    # (1) period + factory inherited, reference flag set -> NO flip.
    for lang in ("vi", "en", "ko"):
        plan, reason = route(_data_ticket(inherited={"period": True, "factory": True}),
                             CTX, COLUMNS, rows=ROWS, today=TODAY)
        check("(1-%s) inherited period+factory -> keep data, inherited_scope" % lang,
              plan.get("kind") == "data" and reason == "inherited_scope")
    # (1b) only the period inherited, the factory stated by the ticket
    # -> the stated factory anchors the ticket to the table: flip stands.
    plan, reason = route(_data_ticket(inherited={"period": True}), CTX, COLUMNS, rows=ROWS, today=TODAY)
    check("(1b) inherited period only, stated factory -> about_result",
          plan.get("kind") == "about_result" and reason is None)
    # (1c) only the factory inherited, the period stated by the ticket
    # -> the stated period anchors the ticket to the table: flip stands.
    plan, reason = route(_data_ticket(inherited={"factory": True}), CTX, COLUMNS, rows=ROWS, today=TODAY)
    check("(1c) inherited factory only, stated period -> about_result",
          plan.get("kind") == "about_result" and reason is None)
    # (2) the same ticket with the scope stated by the ticket itself
    # (no mark) -> E4 still flips to about_result.
    plan, reason = route(_data_ticket(), CTX, COLUMNS, rows=ROWS, today=TODAY)
    check("(2) stated scope, no mark -> about_result",
          plan.get("kind") == "about_result" and reason is None)
    # (2b) an empty mark or a mark with false values is not inheritance.
    plan, reason = route(_data_ticket(inherited={}), CTX, COLUMNS, rows=ROWS, today=TODAY)
    check("(2b) empty mark -> about_result", plan.get("kind") == "about_result" and reason is None)
    plan, reason = route(_data_ticket(inherited={"period": False, "factory": False}),
                         CTX, COLUMNS, rows=ROWS, today=TODAY)
    check("(2c) false mark values -> about_result",
          plan.get("kind") == "about_result" and reason is None)
    # (3) a ticket-stated period that differs from the table ->
    # period_differs, exactly as before the mark existed.
    plan, reason = route(_data_ticket(period=SEP), CTX, COLUMNS, rows=ROWS, today=TODAY)
    check("(3) stated different period (data) -> keep data, period_differs",
          plan.get("kind") == "data" and reason == "period_differs")
    plan, reason = route(_about_ticket(period=SEP), CTX, COLUMNS, rows=ROWS, today=TODAY)
    check("(3b) stated different period (about_result) -> re-query, period_differs",
          plan.get("kind") == "data" and reason == "period_differs")
    plan, reason = route(_about_ticket(factory_span="DJVN"), CTX, COLUMNS, rows=ROWS, today=TODAY)
    check("(3c) stated different factory (about_result) -> re-query, factory_differs",
          plan.get("kind") == "data" and reason == "factory_differs")
    # (4) an about_result ticket whose scope is inherited is not demoted:
    # the table answers a question about itself.
    plan, reason = route(dict(_about_ticket(), _inherited={"period": True, "factory": True}),
                         CTX, COLUMNS, rows=ROWS, today=TODAY)
    check("(4) about_result + inherited scope -> stays about_result",
          plan.get("kind") == "about_result")
    # (5) a stated difference is reported before the inherited mark is
    # consulted: a differing period keeps its own reason.
    plan, reason = route(_data_ticket(inherited={"period": True}, period=SEP),
                         CTX, COLUMNS, rows=ROWS, today=TODAY)
    check("(5) differing period + mark -> period_differs",
          plan.get("kind") == "data" and reason == "period_differs")
    # (6) the factory fill in _validate marks only a session-filled factory.
    plan = ts._validate({"kind": "data", "tool": "san_luong", "args": {}, "missing": []},
                        dict(CTX), {}, "")
    check("(6) _validate fills the session factory and marks it inherited",
          isinstance(plan, dict) and (plan.get("args") or {}).get("factory") == "TMS"
          and (plan.get("_inherited") or {}).get("factory") is True)
    plan = ts._validate({"kind": "data", "tool": "san_luong",
                         "args": {"factory": "DJVN"}, "missing": []}, dict(CTX), {}, "")
    check("(6b) _validate keeps a ticket-stated factory unmarked",
          isinstance(plan, dict) and (plan.get("args") or {}).get("factory") not in (None, "")
          and not (plan.get("_inherited") or {}).get("factory"))
    # (6c) _validate records a model-written from/to as a stated period
    # before dropping the dates, so the fill below cannot mark it.
    plan = ts._validate({"kind": "data", "tool": "san_luong",
                         "args": {"factory": "TMS", "from": AUG[0], "to": AUG[1]}, "missing": []},
                        dict(CTX), {}, "")
    check("(6c) _validate records a written from/to as stated period",
          isinstance(plan, dict) and (plan.get("_scope_stated") or {}).get("period") is True
          and not (plan.get("_inherited") or {}).get("factory"))
    # (7) reconcile_with_text marks a period inherited from the saved
    # context: the text states no period, the context carries August.
    plan = {"kind": "data", "tool": "san_luong", "entity": "production", "args": {}}
    out = ts.reconcile_with_text(plan, "production output by line", dict(CTX))
    check("(7) reconcile inherits the context period and marks it",
          (out.get("args") or {}).get("from") == AUG[0]
          and (out.get("args") or {}).get("to") == AUG[1]
          and (out.get("_inherited") or {}).get("period") is True)
    # (7b) a ticket that already carries its period (the _validate proof)
    # keeps that period through the context fill WITHOUT the mark, so E4
    # may still flip on it (the full-field ticket shape).
    plan = {"kind": "data", "tool": "san_luong", "entity": "production",
            "args": {}, "_scope_stated": {"period": True}}
    out = ts.reconcile_with_text(plan, "production output by line", dict(CTX))
    check("(7b) stated period + context fill -> no inherited mark",
          (out.get("args") or {}).get("from") == AUG[0]
          and not (out.get("_inherited") or {}).get("period"))
    print("%s \u2014 %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
