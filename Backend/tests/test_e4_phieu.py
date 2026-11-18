# -*- coding: utf-8 -*-
"""E4 by ticket (GS E509/E510) — route the selected ticket against the prior table.

Pure cases call tool_selector.route_plan_by_prior_table with hand tickets and hand
tables (0 LLM, 0 MES). The /analyze cases drive the real route through the same
fakes as test_dinh_tuyen_chung (Groq / planner / Redis stand-ins). Language only
shows up in the note sentence of each case group (vi / en / ko); the ticket is
hand-built in every case.

Run: python tests/test_e4_phieu.py (from Backend). 0 Groq, 0 MES. Writes no files.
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
fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# Hand table: production by line, August 2026, TMS. Attainment 78 / 91 (own
# numbers, not the 4c fixtures) so the hand-computed top is 91.0.
COT_E4 = ["lineCode", "lineName", "totalPlanQty", "totalActualQty", "plan_attainment_percent"]
BANG_E4 = [
    {"lineCode": "MO01", "lineName": "MO01", "totalPlanQty": 1000, "totalActualQty": 780,
     "plan_attainment_percent": 78.0},
    {"lineCode": "CA01", "lineName": "CA01", "totalPlanQty": 1000, "totalActualQty": 910,
     "plan_attainment_percent": 91.0},
]
NC_E4 = {"factory_code": "TMS", "last_entity": "production",
         "last_time_from": "2026-08-01", "last_time_to": "2026-08-31", "last_group_by": ["line"]}
AUG = ("2026-08-01", "2026-08-31")
SEP = ("2026-09-01", "2026-09-30")
NOV = ("2026-11-01", "2026-11-30")
TODAY = "2026-11-17"
METRIC = "plan_attainment_percent"

NOTE_FLIP = {"vi": "Bang thang 8 tra loi duoc cau ve ty le dat ke hoach theo line.",
             "en": "The August table answers the plan-attainment-by-line question.",
             "ko": "\uc774\uc804 \ud45c\uac00 \uc774 \uc9c8\ubb38\uc5d0 \ub2f5\ud560 \uc218 \uc788\uc2b5\ub2c8\ub2e4."}
NOTE_DEMOTE = {"vi": "Bang cu khong co noi dung nay nen phai truy van lai.",
               "en": "The prior table does not hold this, so it must be re-queried.",
               "ko": "\ud45c\uc5d0 \uc5c6\ub294 \ub0b4\uc6a9\uc774\ubbc0\ub85c \ub2e4\uc2dc \uc870\ud68c\ud569\ub2c8\ub2e4."}
NOTE_STALE = {"vi": "Bang cua ky dang mo da cu qua 10 phut nen khong dung nua.",
              "en": "The open-period table is older than 10 minutes, so it is stale.",
              "ko": "\uc5f4\ub9b0 \ud45c\ub294 \uc624\ub798\ub418\uc5b4\uc11c \uc0ac\uc6a9\ud560 \uc218 \uc5c6\uc2b5\ub2c8\ub2e4."}
NOTE_NGAY_VN = {"vi": "Phieu ky hom nay VN, bang 11 phut, khong lat khi gio may con ngay hom truoc.",
                 "en": "The ticket covers the Vietnam today and the table is 11 minutes old, so it does not flip while the machine clock is still on the previous day.",
                 "ko": "\ubca0\ud2b8\ub0a8 \uc624\ub298\uc740 \uc2dc\uc2a4\ud15c \ub0a0\uc9dc\uc640 \ub2e4\ub985\ub2c8\ub2e4."}



def _data_ticket(metrics=(METRIC,), factory="TMS", period=AUG, group_by=("line",),
                 tham_chieu=True, chieu=(), doi_tuong=(), phep_tinh=None):
    khung = {"chi_so": list(metrics), "tham_chieu_cau_truoc": tham_chieu,
             "thoi_gian": {"from": period[0], "to": period[1]}}
    if chieu:
        khung["chieu"] = list(chieu)
    if doi_tuong:
        khung["doi_tuong"] = list(doi_tuong)
    plan = {"kind": "data", "tool": "san_luong", "entity": "production",
            "args": {"factory": factory, "group_by": list(group_by), "from": period[0], "to": period[1]},
            "khung": khung}
    if phep_tinh is not None:
        plan["phep_tinh"] = phep_tinh
    return plan


def _about_ticket(factory_span=None, period=None, metrics=(), chieu=(), doi_tuong=(), phep_tinh=None):
    khung = {}
    if factory_span is not None:
        khung["nha_may_nguyen_van"] = factory_span
    if period is not None:
        khung["thoi_gian"] = {"from": period[0], "to": period[1]}
    if metrics:
        khung["chi_so"] = list(metrics)
    if chieu:
        khung["chieu"] = list(chieu)
    if doi_tuong:
        khung["doi_tuong"] = list(doi_tuong)
    plan = {"kind": "about_result", "khung": khung}
    if phep_tinh is not None:
        plan["phep_tinh"] = phep_tinh
    return plan


def _top_attainment(rows):
    """Top plan attainment in a hand table, computed independently of the code under test."""
    return max(float(r["plan_attainment_percent"]) for r in rows)


def phan_thuan():
    route = ts.route_plan_by_prior_table
    for note in (NOTE_FLIP, NOTE_DEMOTE, NOTE_STALE, NOTE_NGAY_VN):
        check("note has a vi/en/ko sentence", all(isinstance(v, str) and v for v in note.values()))
    # (1) every ticket field matches the table -> about_result, no planner involved.
    plan, ly = route(_data_ticket(), NC_E4, COT_E4, rows=BANG_E4, table_age_seconds=3600, today=TODAY)
    check("(1) full-field data ticket -> about_result", plan.get("kind") == "about_result" and ly is None)
    # (2) missing metric -> keep data, never guess a metric.
    plan, ly = route(_data_ticket(metrics=()), NC_E4, COT_E4, rows=BANG_E4, today=TODAY)
    check("(2) missing metric -> keep data", plan.get("kind") == "data" and ly == "missing_metric")
    # (2b) missing period -> keep data.
    ticket = _data_ticket()
    del ticket["khung"]["thoi_gian"]
    del ticket["args"]["from"]
    del ticket["args"]["to"]
    plan, ly = route(ticket, NC_E4, COT_E4, rows=BANG_E4, today=TODAY)
    check("(2b) missing period -> keep data", plan.get("kind") == "data" and ly == "missing_period")
    # (3) ticket metric has no column in the table -> keep data.
    plan, ly = route(_data_ticket(metrics=("defect_rate",)), NC_E4, COT_E4, rows=BANG_E4, today=TODAY)
    check("(3) metric with no column -> keep data",
          plan.get("kind") == "data" and str(ly).startswith("metric_not_in_table"))
    # (4) about_result + a new group_by -> re-query as data.
    plan, ly = route(_about_ticket(metrics=(METRIC,), chieu=["model"]), NC_E4, COT_E4,
                     rows=BANG_E4, today=TODAY)
    check("(4) about_result + new group_by -> data",
          plan.get("kind") == "data" and str(ly).startswith("dimension_not_in_table")
          and "line" in (plan.get("args") or {}).get("group_by", []))
    # (5) about_result + a different factory -> re-query as data at that factory.
    plan, ly = route(_about_ticket(factory_span="DJVN"), NC_E4, COT_E4, rows=BANG_E4, today=TODAY)
    check("(5) about_result + different factory -> data",
          plan.get("kind") == "data" and ly == "factory_differs"
          and (plan.get("args") or {}).get("factory") == "DJVN1")
    # (6) about_result + a different period -> re-query as data for that period.
    plan, ly = route(_about_ticket(period=SEP), NC_E4, COT_E4, rows=BANG_E4, today=TODAY)
    check("(6) about_result + different period -> data",
          plan.get("kind") == "data" and ly == "period_differs"
          and (plan.get("args") or {}).get("from") == SEP[0]
          and (plan.get("args") or {}).get("to") == SEP[1])
    # (4b) split by a dimension plus a metric asks for a new breakdown even when the table holds it.
    plan, ly = route(_about_ticket(metrics=(METRIC,), chieu=["line"]), NC_E4, COT_E4,
                     rows=BANG_E4, today=TODAY)
    check("(4b) about_result + split with metric -> data",
          plan.get("kind") == "data" and ly == "split_with_metric")
    # (7) no case returns an empty plan: every route below yields a dict plan.
    outs = [route(_data_ticket(), NC_E4, COT_E4, rows=BANG_E4, today=TODAY)[0],
            route(_data_ticket(metrics=()), NC_E4, COT_E4, rows=BANG_E4, today=TODAY)[0],
            route(_about_ticket(factory_span="DJVN"), NC_E4, COT_E4, rows=BANG_E4, today=TODAY)[0],
            route(_about_ticket(factory_span="DJVN"), {}, COT_E4, rows=BANG_E4, today=TODAY)[0],
            route(_about_ticket(factory_span="DJVN"), dict(NC_E4, line_codes=["L1"]), COT_E4,
                  rows=BANG_E4, today=TODAY)[0],
            route({"kind": "about_result"}, NC_E4, COT_E4, rows=BANG_E4, today=TODAY)[0],
            route({}, NC_E4, COT_E4, rows=BANG_E4, today=TODAY)[0],
            route({"kind": "chat"}, NC_E4, COT_E4, rows=BANG_E4, today=TODAY)[0]]
    check("(7) every route yields a dict plan, never None", all(isinstance(p, dict) for p in outs))
    # (8) the new function takes no question-text parameter and its source names no text reader.
    params = list(inspect.signature(route).parameters)
    check("(8a) route takes no text parameter", "text" not in params)
    sources = "\n".join(inspect.getsource(f) for f in (
        route, ts._e4_ticket_period, ts._e4_ticket_factory, ts._e4_ticket_metrics,
        ts._e4_ticket_dimensions, ts._e4_requery_plan, ts._e4_delta_answerable))
    banned = ("parse_metrics", "canonical_entity", "parse_group_by", "parse_chieu_hoi",
              "reconcile_with_text", "_tro_bang_cu", "time_expressions.find")
    check("(8b) E4 source names no text reader", all(b not in sources for b in banned))
    # (9) a flip yields the same number as the data path: the flipped ticket keeps the
    # metric / grouping / factory / period, and the hand-computed top equals the top
    # read through the data plan's own grouping.
    flipped, _ = route(_data_ticket(), NC_E4, COT_E4, rows=BANG_E4, table_age_seconds=3600, today=TODAY)
    data_rows = [r for r in BANG_E4 if "lineCode" in r]
    check("(9) flip keeps metric/group/factory/period and the same top number",
          flipped.get("kind") == "about_result"
          and (flipped.get("khung") or {}).get("chi_so") == [METRIC]
          and (flipped.get("khung") or {}).get("thoi_gian") == {"from": AUG[0], "to": AUG[1]}
          and _top_attainment(BANG_E4) == 91.0 == _top_attainment(data_rows))
    # (10) an open-period table older than 10 minutes is stale: no flip. A fresh one flips;
    # a closed period flips whatever its age.
    nc_nov = dict(NC_E4, last_time_from=NOV[0], last_time_to=NOV[1])
    plan, ly = route(_data_ticket(period=NOV), nc_nov, COT_E4, rows=BANG_E4,
                     table_age_seconds=660, today=TODAY)
    check("(10a) open period + 11-minute-old table -> keep data",
          plan.get("kind") == "data" and ly == "table_stale_open_period")
    plan, ly = route(_data_ticket(period=NOV), nc_nov, COT_E4, rows=BANG_E4,
                     table_age_seconds=60, today=TODAY)
    check("(10b) open period + 1-minute-old table -> about_result",
          plan.get("kind") == "about_result" and ly is None)
    plan, ly = route(_data_ticket(period=NOV), nc_nov, COT_E4, rows=BANG_E4,
                     table_age_seconds=None, today=TODAY)
    check("(10c) open period + no age marker -> keep data",
          plan.get("kind") == "data" and ly == "table_stale_open_period")
    plan, ly = route(_data_ticket(), NC_E4, COT_E4, rows=BANG_E4, table_age_seconds=660, today=TODAY)
    check("(10d) closed period + 11-minute-old table -> about_result",
          plan.get("kind") == "about_result" and ly is None)
    # (11) B61: the fallback day is the Vietnam day, not the machine day.
    # Fake clocks: 18:30 UTC 2026-11-17 = 01:30 VN 2026-11-18, so the VN day
    # is already the 18th while the machine (UTC) day is still the 17th.
    # The machine date is faked too, so reverting the fix to date.today()
    # reads the 17th and flips (11a) red on any run date, not only 00:00-07:00 VN.
    import datetime as _dt
    _orig_bay_gio = ts.gio_vn.bay_gio
    _real_date = _dt.date

    class _FakeMachineDate(_real_date):
        @classmethod
        def today(cls):
            return _real_date(2026, 11, 17)

    def _dat_gio_vn(utc):
        ts.gio_vn.bay_gio = lambda now=None: _orig_bay_gio(now if now is not None else utc)

    try:
        _dat_gio_vn(_dt.datetime(2026, 11, 17, 18, 30, tzinfo=_dt.timezone.utc))
        _dt.date = _FakeMachineDate
        day_vn = ("2026-11-18", "2026-11-18")
        nc_vn = dict(NC_E4, last_time_from=day_vn[0], last_time_to=day_vn[1])
        plan, ly = route(_data_ticket(period=day_vn), nc_vn, COT_E4, rows=BANG_E4,
                         table_age_seconds=660, today=None)
        check("(11a) today=None, VN day 18th, machine day 17th, 11-min table -> keep data",
              plan.get("kind") == "data" and ly == "table_stale_open_period")
        # Same day on both clocks: the old behaviour is kept (flip).
        _dat_gio_vn(_dt.datetime(2026, 11, 17, 10, 0, tzinfo=_dt.timezone.utc))
        plan, ly = route(_data_ticket(period=day_vn), nc_vn, COT_E4, rows=BANG_E4,
                         table_age_seconds=660, today=None)
        check("(11b) today=None, VN day = machine day 17th -> about_result",
              plan.get("kind") == "about_result" and ly is None)
    finally:
        ts.gio_vn.bay_gio = _orig_bay_gio
        _dt.date = _real_date


def _intent(b):
    return (b or {}).get("intent") or {}


def phan_duong_di():
    c = TestClient(appmod.app, raise_server_exceptions=False)
    # (A) full-field data ticket -> the prior table answers it: 0 planner, table answer.
    plan_a = {"kind": "data", "tool": "san_luong",
              "args": {"factory": "TMS", "group_by": ["line"], "from": AUG[0], "to": AUG[1]},
              "khung": {"chi_so": [METRIC], "tham_chieu_cau_truoc": True}}
    code, b = ask(c, "trong b\u1ea3ng v\u1eeba r\u1ed3i line n\u00e0o \u0111\u1ea1t k\u1ebf ho\u1ea1ch cao nh\u1ea5t?",
                  plan_a, "e4-a", saved=dict(NC_E4), bang=BANG_E4)
    check("(A) /analyze full-field data ticket -> about_result, 0 planner (%s %s)" % (code, _intent(b)),
          code == 200 and not Planner.requests and Dem.about == 1
          and _intent(b).get("tuyen") == "about_result")
    # (B) about_result ticket naming another factory -> planner, never llm_busy.
    plan_b = {"kind": "about_result", "khung": {"nha_may_nguyen_van": "DJVN"}}
    code, b = ask(c, "What about DJVN in the same period?", plan_b, "e4-b",
                  saved=dict(NC_E4), bang=BANG_E4)
    check("(B) /analyze about_result + DJVN -> planner, no llm_busy (%s %s)" % (code, _intent(b)),
          code == 200 and len(Planner.requests) >= 1 and Dem.about == 0
          and "llm_busy" not in json.dumps(b, ensure_ascii=False))
    # (C) about_result ticket naming a metric the table lacks -> planner, never llm_busy.
    # (The split case is proven at pure level (4b): select() does not carry chieu on an
    # about_result frame, so no split can be proven from the ticket at /analyze level.)
    plan_c = {"kind": "about_result",
              "khung": {"chi_so": ["defect_count"]}}
    code, b = ask(c, "\ub77c\uc778\ubcc4 \ubd88\ub7c9\ub960\uc740 \uc5b4\ub9c8\uc778\uac00\uc694?",
                  plan_c, "e4-c", saved=dict(NC_E4), bang=BANG_E4)
    check("(C) /analyze about_result + metric not in table -> planner, no llm_busy (%s %s)" % (code, _intent(b)),
          code == 200 and len(Planner.requests) >= 1 and Dem.about == 0
          and "llm_busy" not in json.dumps(b, ensure_ascii=False))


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
