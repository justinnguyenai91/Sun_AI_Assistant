# -*- coding: utf-8 -*-
"""E5 by ticket (GS E509/E510) — route a chat ticket against the prior table.

Pure cases call tool_selector.route_chat_by_ticket with hand tickets,
hand frames and hand contexts (0 LLM, 0 MES). The /analyze cases drive
the real route through the same fakes as test_dinh_tuyen_chung (Groq /
planner / Redis stand-ins). Language only shows up in the note sentence
of each case group (vi / en / ko); the ticket is hand-built in every case.

The shared fake ticket maker drops every frame field of a chat plan,
while a real LLM ticket keeps them (kiem_khung proves it), so the
/analyze cases here carry the E5 frame fields through a local wrapper
around that fake maker. No other file is touched.

Run: python tests/test_e5_phieu.py (from Backend). 0 Groq, 0 MES. Writes no files.
"""
import inspect
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
CUT = SRC.index("logging.disable(logging.NOTSET)")
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:CUT], "test_dinh_tuyen_chung(phan dau)", "exec"), NS)  # noqa: S102

install = NS["install"]
restore = NS["restore"]
ask = NS["ask"]
TestClient = NS["TestClient"]
appmod = NS["appmod"]
Planner = NS["Planner"]
Dem = NS["Dem"]
BatLog = NS["BatLog"]
ts = NS["ts"]
HOM_NAY = NS["HOM_NAY"]
fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# Hand table: defects by line, today, DJVN.
NC_E5 = {"factory_code": "DJVN", "last_entity": "defect",
         "last_time_from": HOM_NAY, "last_time_to": HOM_NAY, "last_group_by": ["line"]}
SEP = ("2026-09-01", "2026-09-30")
TODAY = (HOM_NAY, HOM_NAY)

NOTE_KEEP = {"vi": "Bang cu tra loi duoc cau nay nen giu hoi thoai.",
             "en": "The prior table answers this, so the chat route stands.",
             "ko": "\uc774\uc804 \ud45c\uac00 \uc774 \uc9c8\ubb38\uc5d0 \ub2f5\ud560 \uc218 \uc788\uc2b5\ub2c8\ub2e4."}
NOTE_DEMOTE = {"vi": "Bang cu khong co noi dung nay nen phai truy van lai.",
               "en": "The prior table does not hold this, so it must be re-queried.",
               "ko": "\ud45c\uc5d0 \uc5c6\ub294 \ub0b4\uc6a9\uc774\ubbc0\ub85c \ub2e4\uc2dc \uc870\ud68c\ud569\ub2c8\ub2e4."}


def _chat_ticket(factory=None, period=None, metrics=(), chieu=(), tham_chieu=None):
    khung = {}
    if factory is not None:
        khung["nha_may_nguyen_van"] = factory
    if period is not None:
        khung["thoi_gian"] = {"from": period[0], "to": period[1]}
    if metrics:
        khung["chi_so"] = list(metrics)
    if chieu:
        khung["chieu"] = list(chieu)
    if tham_chieu is not None:
        khung["tham_chieu_cau_truoc"] = tham_chieu
    return {"kind": "chat", "khung": khung}


def phan_thuan():
    route = ts.route_chat_by_ticket
    for note in (NOTE_KEEP, NOTE_DEMOTE):
        check("note has a vi/en/ko sentence", all(isinstance(v, str) and v for v in note.values()))
    # (1) a different factory -> backup.
    check("(1) factory differs -> demote", route(_chat_ticket(factory="TMS"), NC_E5) == (True, "factory_differs"))
    # (2) the same factory -> chat.
    check("(2) factory same -> chat", route(_chat_ticket(factory="DJVN"), NC_E5) == (False, None))
    # (3) a missing factory proves no difference -> chat.
    check("(3) factory missing -> chat", route(_chat_ticket(), NC_E5) == (False, None))
    # (4) an unresolvable factory span proves no factory -> chat.
    check("(4) factory unresolvable -> chat",
          route(_chat_ticket(factory="the other factory"), NC_E5) == (False, None))
    # (5) a different period -> backup.
    check("(5) period differs -> demote", route(_chat_ticket(period=SEP), NC_E5) == (True, "period_differs"))
    # (6) the same period -> chat.
    check("(6) period same -> chat", route(_chat_ticket(period=TODAY), NC_E5) == (False, None))
    # (7) a missing / half period proves no difference -> chat.
    check("(7a) period missing -> chat", route(_chat_ticket(), NC_E5) == (False, None))
    check("(7b) period half (from only) -> chat",
          route(_chat_ticket(period=(SEP[0], None)), NC_E5) == (False, None))
    # (8) a metric of another entity, with a back-reference -> backup.
    check("(8) metric differs + tham_chieu -> demote",
          route(_chat_ticket(metrics=("plan_attainment_percent",), tham_chieu=True), NC_E5)
          == (True, "metric_not_in_table:plan_attainment_percent"))
    # (9) the same metric difference, without a back-reference -> chat.
    check("(9) metric differs, no tham_chieu -> chat",
          route(_chat_ticket(metrics=("plan_attainment_percent",)), NC_E5) == (False, None))
    check("(10) metric differs, tham_chieu False -> chat",
          route(_chat_ticket(metrics=("plan_attainment_percent",), tham_chieu=False), NC_E5)
          == (False, None))
    # (11) a metric of the table's own entity -> chat.
    check("(11) metric same entity + tham_chieu -> chat",
          route(_chat_ticket(metrics=("defect_count",), tham_chieu=True), NC_E5) == (False, None))
    # (12) an unknown metric proves no entity -> chat.
    check("(12) metric unknown + tham_chieu -> chat",
          route(_chat_ticket(metrics=("defect_rate",), tham_chieu=True), NC_E5) == (False, None))
    # (13) a new dimension, with a back-reference -> backup.
    check("(13) chieu new + tham_chieu -> demote",
          route(_chat_ticket(chieu=("model",), tham_chieu=True), NC_E5)
          == (True, "dimension_not_in_table:model"))
    # (14) the same dimension -> chat.
    check("(14) chieu same + tham_chieu -> chat",
          route(_chat_ticket(chieu=("line",), tham_chieu=True), NC_E5) == (False, None))
    # (15) a new dimension, without a back-reference -> chat.
    check("(15) chieu new, no tham_chieu -> chat",
          route(_chat_ticket(chieu=("model",)), NC_E5) == (False, None))
    # (16) HAM-CHET V4a (GS E516): stock_only removed, no production caller;
    # a chat ticket whose factory differs from the table demotes (E509/E510).
    check("(16) factory differs -> demote",
          route(_chat_ticket(factory="TMS"), NC_E5) == (True, "factory_differs"))
    # (17) no prior table -> chat.
    check("(17a) no table (empty ctx) -> chat",
          route(_chat_ticket(factory="TMS"), {}) == (False, "no_prior_table"))
    check("(17b) no table (None ctx) -> chat",
          route(_chat_ticket(factory="TMS"), None) == (False, "no_prior_table"))
    # (18) a non-chat ticket is untouched, whatever it names.
    check("(18a) kind data -> untouched",
          route({"kind": "data", "tool": "san_luong", "khung": {"nha_may_nguyen_van": "TMS"}}, NC_E5)
          == (False, None))
    check("(18b) kind about_result -> untouched",
          route({"kind": "about_result", "khung": {"nha_may_nguyen_van": "TMS"}}, NC_E5)
          == (False, None))
    check("(18c) plan None -> untouched", route(None, NC_E5) == (False, None))
    check("(18d) plan not a dict -> untouched", route("rac", NC_E5) == (False, None))
    # (19) the turn frame path (khung_luot): a ticket with no frame of its
    # own is routed by the frame the caller passes; the passed frame wins.
    check("(19a) frame param names another factory -> demote",
          route({"kind": "chat"}, NC_E5, frame={"nha_may_nguyen_van": "TMS"})
          == (True, "factory_differs"))
    check("(19b) frame param wins over the ticket frame -> chat",
          route(_chat_ticket(factory="TMS"), NC_E5, frame={"nha_may_nguyen_van": "DJVN"})
          == (False, None))
    # (20) (P) a follow-up naming no ticket field at all stays chat; the
    # frame carries no entity field for it (CAN-S2, no field is added).
    check("(20) (P) tham_chieu with no field -> chat",
          route(_chat_ticket(tham_chieu=True), NC_E5) == (False, None))
    # (21) every route yields a (bool, reason) pair, never None.
    outs = [route(_chat_ticket(factory="TMS"), NC_E5),
            route(_chat_ticket(), NC_E5),
            route(_chat_ticket(factory="TMS"), {}),
            route({"kind": "data"}, NC_E5),
            route(None, NC_E5),
            route(_chat_ticket(period=SEP), NC_E5)]
    check("(21) every route yields a (bool, reason) pair",
          all(isinstance(o, tuple) and len(o) == 2 and isinstance(o[0], bool) for o in outs))
    # (22) the new function takes no question parameter and its source
    # names no question reader (same bar as E4 case 8).
    params = list(inspect.signature(route).parameters)
    check("(22a) route takes no text parameter", "text" not in params)
    sources = "\n".join(inspect.getsource(f) for f in (
        route, ts._e4_ticket_period, ts._e4_ticket_factory, ts._e4_ticket_metrics,
        ts._e4_ticket_dimensions))
    banned = ("parse_metrics", "canonical_entity", "parse_group_by", "parse_chieu_hoi",
              "reconcile_with_text", "_tro_bang_cu", "time_expressions.find")
    check("(22b) E5 source names no text reader", all(b not in sources for b in banned))



def _intent(b):
    return (b or {}).get("intent") or {}


_original_ticket = NS["_phieu"]


def _ticket_keeping_chat_frame(text, plan):
    """Fake ticket that carries a chat ticket's frame fields (E5 only).

    The shared fake drops every frame field of a chat plan; a real LLM
    ticket keeps them (kiem_khung proves it). This wrapper rebuilds the
    ticket with the E5 fields the plan states, and leaves every other
    plan exactly as the shared fake makes it.
    """
    t = _original_ticket(text, plan)
    if isinstance(plan, dict) and plan.get("kind") == "chat":
        khung = plan.get("khung") if isinstance(plan.get("khung"), dict) else {}
        giu = {k: khung[k] for k in ("nha_may_nguyen_van", "thoi_gian", "chi_so", "chieu",
                                    "tham_chieu_cau_truoc") if k in khung}
        if giu:
            t = NS["_tp"].to_ticket({"kind": "chat", "khung": dict({"chu_the": "khong_ro"}, **giu)})
            t["loai_cau"] = NS["_loai_chat"](text)
    return t


def phan_duong_di():
    c = TestClient(appmod.app, raise_server_exceptions=False)
    bang_loi = [{"lineCode": "L1", "defect_count": 3, "defect_percent": 1.2},
                {"lineCode": "L2", "defect_count": 1, "defect_percent": 0.4}]
    NS["_phieu"] = _ticket_keeping_chat_frame
    try:
        # (A) chat ticket naming another factory on a DJVN table -> planner, never llm_busy.
        plan_a = {"kind": "chat", "khung": {"nha_may_nguyen_van": "TMS", "tham_chieu_cau_truoc": True}}
        code, b = ask(c, "the con TMS ?", plan_a, "e5-a", saved=dict(NC_E5), bang=bang_loi)
        check("(A) /analyze chat + TMS on DJVN table -> planner, no llm_busy (%s %s)" % (code, _intent(b)),
              code == 200 and len(Planner.requests) >= 1
              and "llm_busy" not in json.dumps(b, ensure_ascii=False))
        # (B) the same words with an empty frame -> chat, 0 planner.
        code, b = ask(c, "the con TMS ?", {"kind": "chat"}, "e5-b", saved=dict(NC_E5), bang=bang_loi)
        check("(B) /analyze chat + empty frame -> chat, 0 planner (%s %s)" % (code, _intent(b)),
              code == 200 and not Planner.requests and _intent(b).get("tuyen") == "chat")
        # (C) a greeting on the same table -> chat, 0 planner.
        code, b = ask(c, "cam on nhe", {"kind": "chat"}, "e5-c", saved=dict(NC_E5), bang=bang_loi)
        check("(C) /analyze 'cam on' -> chat, 0 planner (%s %s)" % (code, _intent(b)),
              code == 200 and not Planner.requests and _intent(b).get("tuyen") == "chat")
    finally:
        NS["_phieu"] = _original_ticket


import io as _io  # noqa: E402

import logging  # noqa: E402

sys.stdout = _io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8") if not isinstance(sys.stdout, _io.TextIOWrapper) else sys.stdout
logging.disable(logging.NOTSET)
logging.getLogger().addHandler(BatLog())
logging.getLogger().setLevel(logging.INFO)
install()
try:
    phan_thuan()
    phan_duong_di()
finally:
    restore()
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)

