# -*- coding: utf-8 -*-
"""B09d2g tester doc lap vong 1 — bo sung ca pha ngoai pham vi coder da viet (test_b09d2g.py).

Khong Groq / MES / sun_dw.

  (1) Gia tri AM (plan vuot/am ty le dat ke hoach) qua ca 3 nhanh C/L/G, asc/desc + limit.
  (2) Nhanh gom nhieu chieu (group_by list) qua duong ke hoach THAT (to_semantic_plan ->
      DecisionEngine -> QueryBuilder, khong goi LLM/Groq) voi "top" nhung KHONG dat order_by:
      execution_plan phai co group_by la list + limit, KHONG co order_by -> _response_phase
      phai tra DU dong (luat 5), khong bia "top N". Nha may la (XYZ9) khong lam sai ket qua.
  (3) Truong hop field order_by khac HOA/THUONG voi khoa THAT duoc enrich_rows tinh ra
      (plan_attainment_percent, khong phai cot "v" gia lap) tren nhanh L va G, gom ca gia tri am
      (actual < 0, vd dieu chinh am) va gia tri > 100%.
  (4) Bang rong qua duong ke hoach thuc (2) -> {"data": [], "count": 0}, khong nem.

Chay:  python tests/test_b09d2g_tester1.py   (tu thu muc Backend)
"""
import os
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)

from app.adapters import mes_api_adapter as maa  # noqa: E402
from app.planner.planner import Planner  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def _pl():
    return Planner(None, None, maa.ApiDataAdapter())


def _line_of(r):
    return r.get("lineCode") or r.get("line")


LINES = ["L1", "L2", "L3", "L4", "L5"]


# ---------------------------------------------------------------- (1) gia tri am
def case_am():
    # C: computed — tile_x = actual_qty/plan_qty*100, co dong AM (plan < 0, "ty le" ra am that)
    src = [{"lineCode": ln, "planQty": p, "actualQty": a}
           for ln, p, a in zip(LINES, [100, -50, 100, -20, 100], [80, 40, -30, 10, 200])]

    def st(f):
        return {"plan": {"measure": {"op": "sum", "field": f}, "dimension_fields": {"line": ["lineCode"]}},
                "rows": [dict(r) for r in src]}
    ep = {"type": "computed", "group_by": "line",
          "order_by": {"field": "tile_x", "direction": "asc"}, "limit": 2,
          "formula": {"metric": "tile_x", "formula": "actual_qty / plan_qty * 100",
                      "variables": {"actual_qty": "actual_qty", "plan_qty": "plan_qty"}}}
    data = {"plan_qty": st("planQty"), "actual_qty": st("actualQty")}
    out = _pl()._response_phase(data, ep)
    # tile_x: L1=80, L2=-80, L3=-30, L4=-50, L5=200 -> asc: L2(-80), L4(-50), L3(-30), L1(80), L5(200)
    got = [r.get("line") for r in out["data"]]
    check("(1) C ty le am, asc limit 2 -> L2, L4 (co 2 am sap dung chieu, am nhat truoc): %s" % got,
          got == ["L2", "L4"])
    ep["order_by"]["direction"] = "desc"
    out = _pl()._response_phase(data, ep)
    got = [r.get("line") for r in out["data"]]
    check("(1) C ty le am, desc limit 2 -> L5, L1 (duong truoc am): %s" % got, got == ["L5", "L1"])

    # L/G: aggregate that qua planQty/actualQty am -> plan_attainment_percent am that (enrich khong mock).
    # compute_achievement_rate chi tra so khi plan > 0 (plan am -> None, khong phai 0), nen giu plan duong,
    # actual am/0/vuot 100% de co ca am va > 100% tren cung cot thuc.
    for br, gb in (("L", "line"), ("G", ["line", "model"])):
        rows = [{"id": i, "lineCode": ln, "modelCode": "M1", "planQty": p, "actualQty": a,
                 "defectQty": 0.0, "tactTime": 10.0}
                for i, (ln, p, a) in enumerate(zip(LINES, [100, 100, 100, 100, 100], [80, -40, -10, 10, 200]))]
        ep2 = {"group_by": gb, "order_by": {"field": "plan_attainment_percent", "direction": "asc"}, "limit": 1}
        out = _pl()._response_phase([dict(r) for r in rows], ep2)
        got = [_line_of(r) for r in out["data"]]
        check("(1) %s plan_attainment_percent am, asc limit 1 -> L2 (-40%%): %s (%d dong, ty le=%r)"
              % (br, got, out["count"], [r.get("plan_attainment_percent") for r in out["data"]]),
              got == ["L2"] and out["count"] == 1)


# ---------------------------------------------------------------- (2) ke hoach thuc, nhieu chieu
def _plan_qua_schema(entity, args, text):
    from app.planner import tool_selector as TS
    from app.planner.decision_engine import DecisionEngine

    sp = TS.to_semantic_plan({"tool": entity, "entity": entity, "args": args}, text)
    return DecisionEngine().decide(sp)


def case_multidim_real_plan():
    args = {"factory": "XYZ9", "from": "2026-08-01", "to": "2026-08-31",
            "group_by": ["line", "model"], "top": 2}
    ep = _plan_qua_schema("production", args, "top 2 line/model production output")
    check("(2) ke hoach thuc: group_by la list, limit 2, KHONG dat order_by: %s"
          % {k: ep.get(k) for k in ("group_by", "limit", "order_by", "entity")},
          isinstance(ep.get("group_by"), list) and ep.get("limit") == 2 and not ep.get("order_by"))
    rows = [{"id": i, "lineCode": ln, "modelCode": "M1", "planQty": 100.0, "actualQty": 50.0 + i,
             "defectQty": 1.0, "tactTime": 10.0} for i, ln in enumerate(LINES)]
    out = _pl()._response_phase([dict(r) for r in rows], ep)
    got = [_line_of(r) for r in out["data"]]
    check("(2) nha may la (XYZ9) + top 2 khong order_by -> du 5 dong, khong bia top2: %s (%d dong)"
          % (got, out["count"]), out["count"] == 5 and sorted(got) == sorted(LINES))

    # Rong qua duong giong: data = [] -> khong nem, count 0
    out0 = _pl()._response_phase([], ep)
    check("(2) bang rong qua ke hoach thuc -> count 0, khong nem: %r" % out0,
          out0.get("count") == 0 and out0.get("data") == [])


# ---------------------------------------------------------------- (3) hoa/thuong tren khoa THAT + am/>100%
def case_case_insensitive_real_field():
    rows = [{"id": i, "lineCode": ln, "modelCode": "M1", "planQty": p, "actualQty": a,
             "defectQty": 0.0, "tactTime": 10.0}
            for i, (ln, p, a) in enumerate(zip(LINES, [100, 100, 100, 100, 100],
                                                [80, -30, 150, 0, 95]))]
    for gb, br in (("line", "L"), (["line", "model"], "G")):
        ep = {"group_by": gb, "order_by": {"field": "Plan_Attainment_Percent", "direction": "desc"}, "limit": 1}
        out = _pl()._response_phase([dict(r) for r in rows], ep)
        got = [_line_of(r) for r in out["data"]]
        # ty le: L1=80, L2=-30, L3=150, L4=0, L5=95 -> desc top1 = L3 (150%)
        check("(3) %s field hoa/thuong khac khoa that 'Plan_Attainment_Percent' -> sap dung, top1=L3 (150%%): %s"
              % (br, got), got == ["L3"])


def main():
    for fn in (case_am, case_multidim_real_plan, case_case_insensitive_real_field):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            check("%s: loi %r" % (fn.__name__, e), False)
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
    if fails:
        sys.exit(1)


if __name__ == "__main__":
    main()
