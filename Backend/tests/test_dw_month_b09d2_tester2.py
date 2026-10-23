# -*- coding: utf-8 -*-
"""B09d2 + B09d1a — tester vong 2 (doc lap, khong Groq/MES/kho that). Dung lai bo gia test_dw_month_b09d2 /
test_dw_month_b09d1.

  (1) cong pham vi: them None / "" / " " / NBSP / U+3000 (khong gui) va "0" / U+200B / BOM (co gui) — ca hai duong
  (2) tact: ke hoach THAT cua planner (duong schema LLM + duong semantic) cho cau "line nao tact cao nhat" —
      planner KHONG dat order_by / metrics -> chi raw_query mang chu "tact"; metrics=['takt_time'] (chinh ta takt);
      tieng Han; cau thuong van doc kho
  (3) do phu: ngay rong, dong ngoai khoang, ranh 31/07..01/08, vat nam 3 thang thieu giua; loi thanh pham cung luat

Chay:  python tests/test_dw_month_b09d2_tester2.py   (tu thu muc Backend)
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import test_dw_month_b09d2 as H  # noqa: E402  (boc lai sys.stdout utf-8)
from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.adapters import mes_api_adapter as maa  # noqa: E402
from app.planner.decision_engine import DecisionEngine  # noqa: E402
from app.planner.semantic_resolver import SemanticResolver  # noqa: E402
from app.planner import tool_selector  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def po_path(res):
    rows, checks, fetches, pcalls, notes = res
    if isinstance(rows, list) and not fetches and len(pcalls) == 1 and all("poCount" in r for r in rows):
        return "kho"
    if isinstance(rows, list) and len(fetches) == 1 and all("poCount" not in r for r in rows):
        return "api"
    return "khac %r" % ((type(rows).__name__, len(fetches), len(pcalls)),)


def df_path(res):
    rows, checks, fetches, dcalls, notes = res
    if isinstance(rows, list) and not fetches and dcalls and notes:
        return "kho"
    if isinstance(rows, list) and len(fetches) == 1 and not notes:
        return "api"
    return "khac %r" % ((type(rows).__name__, len(fetches), len(dcalls), len(notes)),)


SNAP = "raw_tms_20261004"


# ---------------------------------------------------------------- (1) pham vi
def case_scope():
    for v in (None, "", " ", "\xa0", "\u3000", "\t\n"):
        r = H.run(H.splan("prod.stat.line", "line", extra={"linePks": v}), snap=SNAP)
        check("(1) PO linePks=%r -> kho: %s" % (v, po_path(r)), po_path(r) == "kho")
    for v in ("0", "\u200b", "\ufeff", -1):
        r = H.run(H.splan("prod.stat.line", "line", extra={"linePks": v}), snap=SNAP)
        sent = r[2] and str(r[2][0][1].get("linePks")) == str(v)  # GET doi so -> chuoi
        check("(1) PO linePks=%r -> api va MES nhan dung gia tri: %s" % (v, po_path(r)), po_path(r) == "api" and sent)
        check("(1) ... khong doc kho", r[3] == [])
    # dieu kien cong == dieu kien gui (bang chan tri)
    for v in (None, "", " ", "\xa0", "0", 0, False, [], {}, "\u200b", "x"):
        mes_sends = not (v is None or (isinstance(v, str) and not v.strip()))
        check("(1) _dw_param_set(%r) == dieu kien gui MES" % (v,), maa._dw_param_set(v) == mes_sends)


# ---------------------------------------------------------------- (2) tact qua planner that
def _decide_semantic(q):
    sp = SemanticResolver().resolve({"intent": {"raw_query": q}, "user_input": q, "context": {"factoryCode": "FAC01"}})
    return DecisionEngine().decide(sp)


def _decide_schema(q, group_by):
    tp = {"entity": "production", "args": {"factory": "FAC01", "from": "2026-08-01", "to": "2026-08-31",
                                           "group_by": group_by}}
    # BAI 54 v4: to_semantic_plan khong nhan / chep auth nua (token nguoi hoi chi o khai bao); ke hoach chay ghep o _as_dw_plan
    sp = tool_selector.to_semantic_plan(tp, q)
    return DecisionEngine().decide(sp)


def _as_dw_plan(ep, tid="prod.stat.line", gb="line"):
    """Ghep cac khoa planner dat (raw_query / order_by / metrics) vao ke hoach chay duoc tren bo gia."""
    p = H.splan(tid, gb)
    for k in ("raw_query", "order_by", "metrics"):
        if ep.get(k) is not None:
            p[k] = ep.get(k)
    return p


def case_tact():
    q = "line nào tact cao nhất tháng 8/2026"
    ep = _decide_schema(q, ["line"])
    check("(2) duong schema: planner khong dat order_by/metrics cho cau tact (bang chung) ob=%r m=%r"
          % (ep.get("order_by"), ep.get("metrics")), ep.get("order_by") is None and not ep.get("metrics"))
    # B09d4b (doi co chu dich): kho co tu / mau tact (facts_daily_po.tact_sum / tact_po_count) -> cau tact thang dong
    # doc kho, khong con phai ve API
    r = H.run(_as_dw_plan(ep), snap=SNAP)
    check("(2) schema '%s' -> kho (B09d4b kho co tact): %s" % (q, po_path(r)), po_path(r) == "kho")

    ep = _decide_semantic(q + " TMS")
    r = H.run(_as_dw_plan(ep, ep.get("template_id") or "prod.stat.month.line", ep.get("group_by") or "line"),
              snap=SNAP)
    check("(2) semantic '%s' (tid=%s) -> kho (B09d4b): %s" % (q, ep.get("template_id"), po_path(r)),
          po_path(r) == "kho")

    p = H.splan("prod.stat.line", "line")
    p["metrics"] = ["takt_time"]
    r = H.run(p, snap=SNAP)
    check("(2) metrics=['takt_time'] (chinh ta takt, ontology) -> kho (B09d4b): %s" % po_path(r), po_path(r) == "kho")

    p = H.splan("prod.stat.line", "line")
    p["raw_query"] = "8월 택트 타임이 가장 높은 라인은?"
    r = H.run(p, snap=SNAP)
    check("(2) tieng Han 'taekteu' -> kho (B09d4b): %s" % po_path(r), po_path(r) == "kho")

    # khong chan nham: cau thuong + aggregates template co avgTactTime
    ep = _decide_schema("thống kê sản xuất theo line tháng 8/2026", ["line"])
    r = H.run(_as_dw_plan(ep), snap=SNAP)
    check("(2) cau thuong prod.stat.line thang dong -> kho: %s" % po_path(r), po_path(r) == "kho")
    ep = _decide_semantic("thống kê sản xuất theo line tháng 8/2026 TMS xếp theo tact")
    r = H.run(_as_dw_plan(ep), snap=SNAP)
    check("(2) 'xep theo tact' (order_by avgTactTime) -> kho (B09d4b): %s" % po_path(r), po_path(r) == "kho")


# ---------------------------------------------------------------- (3) do phu
def case_coverage():
    tid, gb = "prod.stat.line", "line"
    p = lambda frm, to: H.splan(tid, gb, frm=frm, to=to)  # noqa: E731
    r = H.run(p("2026-07-31", "2026-08-01"), snap=SNAP, rows=[H.prow(date(2026, 8, 1), "L1", "M1", 1, 10, 10, 0)])
    check("(3) ranh 31/07..01/08 chi co dong 08 -> api: %s" % po_path(r), po_path(r) == "api")
    r = H.run(p("2026-07-31", "2026-08-01"), snap=SNAP,
              rows=[H.prow(date(2026, 7, 31), "L1", "M1", 1, 10, 10, 0),
                    H.prow(date(2026, 8, 1), "L1", "M1", 1, 10, 10, 0)])
    check("(3) ranh 31/07..01/08 du hai thang -> kho: %s" % po_path(r), po_path(r) == "kho")
    # dong ngoai khoang (kho tra du) khong duoc tinh la phu thang trong khoang
    r = H.run(p("2026-07-01", "2026-08-31"), snap=SNAP,
              rows=[H.prow(date(2026, 6, 30), "L1", "M1", 1, 10, 10, 0),
                    H.prow(date(2026, 8, 3), "L1", "M1", 1, 10, 10, 0)])
    check("(3) dong 06 + 08, hoi 07..08 -> api: %s" % po_path(r), po_path(r) == "api")
    # ngay rong / None
    r = H.run(p("2026-08-01", "2026-08-31"), snap=SNAP, rows=[H.prow(None, "L1", "M1", 1, 10, 10, 0)])
    check("(3) plan_date None -> api: %s" % po_path(r), po_path(r) == "api")
    # vat nam 3 thang, thieu thang giua
    r = H.run(p("2025-11-01", "2026-01-31"), snap=SNAP,
              rows=[H.prow(date(2025, 11, 5), "L1", "M1", 1, 10, 10, 0),
                    H.prow(date(2026, 1, 5), "L1", "M1", 1, 10, 10, 0)])
    check("(3) 11/2025..01/2026 thieu 12 -> api: %s" % po_path(r), po_path(r) == "api")
    # don vi ham
    check("(3) months_missing chuoi ngay co gio", maa._dw_months_missing(
        date(2026, 7, 1), date(2026, 8, 31), ["2026-07-31T23:59:00", "2026-08-01"]) == [])
    check("(3) months_missing rong", maa._dw_months_missing(date(2026, 8, 1), date(2026, 8, 31), []) == ["2026-08"])


def main():
    mes_gateway.request = H.MES.request
    dw_reader._run = H.KHO.run
    try:
        H.env()
        for fn in (case_scope, case_tact, case_coverage):
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                check("%s nem loi %r" % (fn.__name__, e), False)
    finally:
        mes_gateway.request = H.REAL["request"]
        dw_reader._run = H.REAL["_run"]
        for k, v in H.SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
