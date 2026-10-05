# -*- coding: utf-8 -*-
"""B09d2 — ca co tinh lam hong (tester doc lap). Dung lai bo gia cua test_dw_month_b09d2 (MES gia + kho gia),
khong goi Groq / MES / sun_dw.

Chay:  python tests/test_dw_month_b09d2_tester.py   (tu thu muc Backend)
"""
import os
import sys
from datetime import date
from decimal import Decimal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import test_dw_month_b09d2 as H  # noqa: E402  (boc lai sys.stdout utf-8)
from app.adapters import dw_reader, mes_gateway  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def is_api(res):
    rows, checks, fetches, pcalls, notes = res
    return isinstance(rows, list) and len(fetches) == 1 and not pcalls and all("poCount" not in r for r in rows)


def is_kho(res):
    rows, checks, fetches, pcalls, notes = res
    return isinstance(rows, list) and not fetches and len(pcalls) == 1 and all("poCount" in r for r in rows)


def case_gate():
    tid, gb = "prod.stat.line", "line"
    # vat nam, ca hai thang da dong
    r = H.run(H.splan(tid, gb, frm="2025-12-15", to="2026-01-10"), snap="raw_tms_20261004", rows=H.YEAR_ROWS)
    check("vat nam 15/12..10/01 ban sao 04/10 -> kho, khoang dung %r" % (r[3],),
          is_kho(r) and r[3] == [("FAC01", date(2025, 12, 15), date(2026, 1, 10))])
    # ranh 31/12: ban sao dung ngay 31/12 -> chua du thang 12 -> API; ban sao 01/01 -> kho
    r = H.run(H.splan(tid, gb, frm="2025-12-01", to="2025-12-31"), snap="raw_tms_20251231")
    check("thang 12 + ban sao 31/12 -> API", is_api(r))
    r = H.run(H.splan(tid, gb, frm="2025-12-01", to="2025-12-31"), snap="raw_tms_20260101", rows=H.YEAR_ROWS[:1])
    check("thang 12 + ban sao 01/01 -> kho", is_kho(r))
    # gio co mui gio +07:00 -> lay ngay lich
    r = H.run(H.splan(tid, gb, extra={"from": "2026-08-01T00:00:00+07:00", "to": "2026-08-31T23:59:59+07:00"}),
              snap="raw_tms_20261004")
    check("from/to co gio +07:00 -> kho, ngay 01/08..31/08 %r" % (r[3],),
          is_kho(r) and r[3] == [("FAC01", date(2026, 8, 1), date(2026, 8, 31))])
    # moc cuoi kieu "to = ngay 1 thang sau" + ban sao trong thang 09 -> thang 09 chua dong -> API
    r = H.run(H.splan(tid, gb, to="2026-09-01"), snap="raw_tms_20260901")
    check("to=01/09 ban sao 01/09 -> API (thang 09 mo)", is_api(r))
    # tham so pham vi kieu khong phai chuoi
    # linePks=0 (so 0, falsy) duoc gui sang MES nhung _po_from_dw bo qua -> ghi nhan vat, khong kiem o day
    for k, v in (("linePks", ["FAC01-1"]), ("modelId", 12), ("prodStatus", ["COMPLETE"]),
                 ("processType", {"code": "ASSY"}), ("teamPks", 7)):
        r = H.run(H.splan(tid, gb, extra={k: v}), snap="raw_tms_20261004")
        check("pham vi %s=%r -> API, 0 doc kho" % (k, v), is_api(r))
    # group_by sai hoa / chuoi phay / chieu la
    for g in ("LINE", "line,shift", ["line", "shift"], ["line", "date"], ["year"], ["week"], ["quarter"]):
        r = H.run(H.splan(tid, g), snap="raw_tms_20261004")
        check("group_by %r -> API" % (g,), is_api(r))
    # ngay hong
    for frm, to in (("2026-02-30", "2026-03-31"), ("2026-08", "2026-08-31"), ("abc", "2026-08-31")):
        r = H.run(H.splan(tid, gb, frm=frm, to=to), snap="raw_tms_20261004")
        check("ngay hong %s..%s -> khong doc kho" % (frm, to), not r[3])
    # template khong co trong danh sach / entity khac
    r = H.run(H.splan("prod.stat.process", "process"), snap="raw_tms_20261004")
    check("prod.stat.process -> khong doc kho lenh", not r[3])
    # MES TEST viet thuong
    r = H.run(H.splan(tid, gb, factory="fac01"), snap="raw_tms_20261004")
    check("factoryCode 'fac01' (MES TEST viet thuong) -> khong doc kho %r" % (r[3],), not r[3])


def case_bad_rows():
    tid, gb = "prod.stat.line", "line"
    base = H.DW_ROWS[0]
    for col, v in (("po_count", Decimal("Infinity")), ("defect_qty", Decimal("-Infinity")),
                   ("actual_qty", "abc"), ("po_count", Decimal("NaN")), ("plan_qty", float("nan"))):
        r = H.run(H.splan(tid, gb), snap="raw_tms_20261004", rows=[H.DW_ROWS[1], dict(base, **{col: v})])
        check("kho %s=%r -> ca cau ve API" % (col, v), isinstance(r[0], list) and len(r[2]) == 1
              and all("poCount" not in x for x in r[0]) and not any("kho bản sao" in n[0] for n in r[4]))
    # NULL: po_count None -> 0 lenh, khong vo
    r = H.run(H.splan(tid, gb), snap="raw_tms_20261004",
              rows=[dict(base, po_count=None, actual_qty=None, plan_qty=None, defect_qty=None)])
    check("kho dong toan NULL -> kho, so 0", is_kho(r) and r[0][0]["poCount"] == 0.0 and r[0][0]["planQty"] == 0.0)
    # line_code / model_code NULL (co that o TMS 2024-03)
    rows = [dict(base, line_code=None), H.DW_ROWS[3]]
    p = H.splan(tid, gb)
    r = H.run(p, snap="raw_tms_20261004", rows=rows)
    out = H.respond(p, r[0])["data"] if is_kho(r) else []
    check("line NULL -> khong vo, tong lenh = 3 + 4 %r" % ([(x.get("lineCode"), x.get("orderCount")) for x in out],),
          sum(x.get("orderCount") or 0 for x in out) == 7 and len(out) == 2)
    # so am giu nguyen (luat 5: so tu du lieu, khong giau)
    rows = [dict(base, actual_qty=Decimal("-5"))]
    p = H.splan(tid, gb)
    r = H.run(p, snap="raw_tms_20261004", rows=rows)
    out = H.respond(p, r[0])["data"] if is_kho(r) else []
    check("thuc te am giu nguyen -5", out and out[0].get("totalActualQty") == -5.0)


def case_planner_more():
    # group_by trung chieu
    p = H.splan("prod.stat.month.line", ["line", "line"])
    r = H.run(p, snap="raw_tms_20261004")
    out = H.respond(p, r[0])["data"] if is_kho(r) else []
    check("group_by [line, line] -> 2 line, ke hoach 600/400 %r" % ([x.get("totalPlanQty") for x in out],),
          sorted(x.get("totalPlanQty") for x in out) == [400.0, 600.0])
    # moi chieu: tact None, khong 0; khong lo cot noi bo
    for tid, g in (("prod.stat.line.model", ["line", "model"]), ("prod.stat.model", ["model"]),
                   ("prod.stat.month.line", ["month", "line"]), ("prod.achievement.month", ["month"])):
        p = H.splan(tid, g)
        r = H.run(p, snap="raw_tms_20261004")
        out = H.respond(p, r[0])["data"] if is_kho(r) else []
        check("%s: avgTactTime None moi dong" % tid, out and all(x.get("avgTactTime") is None for x in out))
        check("%s: khong lo __tactCount/__orderCount/sumTactTime" % tid,
              out and not any(k.startswith("__") or k == "sumTactTime" for x in out for k in x))
    # prod.achievement.month: tong thang = tong kho
    p = H.splan("prod.achievement.month", ["month"])
    r = H.run(p, snap="raw_tms_20261004")
    out = H.respond(p, r[0])["data"] if is_kho(r) else []
    check("achievement.month [month]: 1 dong 2026-08, plan 1000 actual 920, % dat 92",
          len(out) == 1 and out[0].get("month") == "2026-08" and out[0].get("totalPlanQty") == 1000.0
          and out[0].get("totalActualQty") == 920.0 and out[0].get("plan_attainment_percent") == 92.0)
    # Diem 3 cua dieu phoi: group_by chuoi "month" (dung templates.yaml) -> B09d2c: gop nhu ["month"], khong dong tho
    p = H.splan("prod.achievement.month", "month")
    r = H.run(p, snap="raw_tms_20261004")
    out = H.respond(p, r[0])["data"] if is_kho(r) else []
    check("achievement.month 'month' (chuoi): 1 dong 2026-08, plan 1000 actual 920, %% dat 92 %r" % (out,),
          len(out) == 1 and out[0].get("month") == "2026-08" and out[0].get("totalPlanQty") == 1000.0
          and out[0].get("totalActualQty") == 920.0 and out[0].get("plan_attainment_percent") == 92.0)
    # order_by tact tren duong kho: ket qua sap theo None (vo nghia) -> ghi nhan
    p = H.splan("prod.stat.line", "line")
    p["order_by"] = {"field": "avgTactTime", "direction": "desc"}
    r = H.run(p, snap="raw_tms_20261004")
    print("  [do] order_by avgTactTime tren cau thang dong: %s" % ("KHO (tact None)" if is_kho(r) else "API"))


def main():
    mes_gateway.request = H.MES.request
    dw_reader._run = H.KHO.run
    try:
        H.env()
        case_gate()
        case_bad_rows()
        case_planner_more()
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
