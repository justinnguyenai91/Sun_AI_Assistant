# -*- coding: utf-8 -*-
"""B09d2 vong sua 1 — ba cong them cua duong kho lenh SX (dung lai bo gia test_dw_month_b09d2, khong Groq/MES/kho):
  (1) "co tham so pham vi" = DUNG dieu kien gui sang MES: 0 / False / [] / {} la co -> API; None / "" / "  " la khong
  (2) cau sap xep / chi so / cot / loc theo tact -> API (kho khong co tact, top-N vo nghia); aggregates
      cua template (luon co avgTactTime) khong tinh
  (3) do phu kho: moi thang lich trong [from, to] phai co >= 1 dong facts_daily_po, thieu thang nao -> API
Moi cong co ca dot bien (bo cong -> ca nay phai hong).

Chay:  python tests/test_dw_month_b09d2_sua1.py   (tu thu muc Backend)
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import test_dw_month_b09d2 as H  # noqa: E402  (boc lai sys.stdout utf-8)
from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.adapters import mes_api_adapter as maa  # noqa: E402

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


def is_api_sau_kho(res):
    """Da doc kho (1 luot) nhung kho thieu thang -> roi ve API: 1 luot MES lay du lieu, ban ghi API."""
    rows, checks, fetches, pcalls, notes = res
    return isinstance(rows, list) and len(fetches) == 1 and len(pcalls) == 1 and rows and \
        all("poCount" not in r for r in rows) and not notes


def is_kho(res):
    rows, checks, fetches, pcalls, notes = res
    return isinstance(rows, list) and not fetches and len(pcalls) == 1 and all("poCount" in r for r in rows)


SNAP = "raw_tms_20261004"


# ---------------------------------------------------------------- (1) tham so pham vi
def case_scope():
    tid, gb = "prod.stat.line", "line"
    for v in (0, False, [], {}, 0.0):
        r = H.run(H.splan(tid, gb, extra={"linePks": v}), snap=SNAP)
        check("(1) linePks=%r -> API" % (v,), is_api(r))
        # cung gia tri phai thuc su duoc gui sang MES (neu khong thi API cung khong thu hep, ca nay vo nghia)
        sent = r[2][0][1] if r[2] else {}
        check("(1) linePks=%r co trong tham so gui MES %r" % (v, sent), "linePks" in sent)
    for v in (None, "", "   ", " "):
        r = H.run(H.splan(tid, gb, extra={"linePks": v}), snap=SNAP)
        check("(1) linePks=%r -> kho (khong gui MES)" % (v,), is_kho(r))
    # zero-width khong bi strip() bo -> MES nhan gia tri -> cong kho cung phai coi la co
    r = H.run(H.splan(tid, gb, extra={"linePks": "​"}), snap=SNAP)
    check("(1) linePks=U+200B -> API, va co trong tham so gui MES",
          is_api(r) and "linePks" in (r[2][0][1] if r[2] else {}))
    r = H.run(H.splan(tid, gb, extra={"modelId": 0}), snap=SNAP)
    check("(1) modelId=0 -> API", is_api(r))
    # hop dong: _dw_param_set trung khop dieu kien bo qua cua _apply_fixed_and_mapped
    for v, want in ((0, True), (False, True), ([], True), ({}, True), ("x", True), (None, False), ("", False),
                    (" \t", False), (" ", False), ("​", True)):
        check("(1) _dw_param_set(%r) == %r" % (v, want), maa._dw_param_set(v) is want)
    # dot bien: cong cu `str(v or "")` coi 0 la khong co -> phai khac cong moi o 0
    old = [k for k in ("linePks",) if str({"linePks": 0}.get(k) or "").strip()]
    check("(1) dot bien: cong cu bo sot linePks=0 (cong moi bat)", old == [] and
          maa._dw_scoped({"linePks": 0}, ("linePks",)) == ["linePks"])


# ---------------------------------------------------------------- (2) tact
def case_tact():
    tid, gb = "prod.stat.line", "line"
    variants = (("order_by avgTactTime", {"order_by": {"field": "avgTactTime", "direction": "desc"}}),
                ("order_by tactTime asc", {"order_by": {"field": "tactTime", "direction": "asc"}}),
                ("metrics [avgTactTime]", {"metrics": ["avgTactTime"]}),
                ("columns [lineCode, avgTactTime]", {"columns": ["lineCode", "avgTactTime"]}),
                ("sort chuoi 'AvgTactTime desc'", {"sort": "AvgTactTime desc"}))
    for name, extra in variants:
        p = H.splan(tid, gb)
        p.update(extra)
        r = H.run(p, snap=SNAP)
        # B09d4b (doi co chu dich): kho co tu / mau tact -> sap / cot / chi so tact doc kho; LOC tact van API (duoi)
        check("(2) %s -> kho (B09d4b)" % name, is_kho(r))
    # loc theo tact nam trong filters
    p = H.splan(tid, gb, extra={"tactTimeMin": 30})
    check("(2) filters tactTimeMin -> API", is_api(H.run(p, snap=SNAP)))
    # dot bien: sap theo cot kho co -> van kho; aggregates template (co avgTactTime) khong chan kho
    p = H.splan(tid, gb)
    p["order_by"] = {"field": "totalPlanQty", "direction": "desc"}
    check("(2) order_by totalPlanQty -> kho (cong tact khong chan nham)", is_kho(H.run(p, snap=SNAP)))
    p = H.splan(tid, gb)
    check("(2) aggregates cua template co avgTactTime %r" % ([m.get("name") for m in p.get("aggregates") or []],),
          any("Tact" in str(m.get("name")) for m in p.get("aggregates") or []))
    check("(2) ... ma cau khong hoi tact van doc kho", is_kho(H.run(p, snap=SNAP)))
    check("(2) _dw_plan_needs_tact: order_by None / {} -> False",
          not maa._dw_plan_needs_tact({"order_by": None, "metrics": {}}))


# ---------------------------------------------------------------- (3) do phu kho
def case_coverage():
    tid, gb = "prod.stat.line", "line"
    nov, dec, jan = (H.prow(date(2025, 11, 5), "L1", "M1", 1, 10, 10, 0),
                     H.prow(date(2025, 12, 5), "L1", "M1", 1, 10, 10, 0),
                     H.prow(date(2026, 1, 5), "L1", "M1", 1, 10, 10, 0))
    r = H.run(H.splan(tid, gb, frm="2025-11-01", to="2026-01-31"), snap=SNAP, rows=[dec, jan])
    check("(3) 11/2025..01/2026 kho thieu thang 11 -> API", is_api_sau_kho(r))
    r = H.run(H.splan(tid, gb, frm="2025-11-01", to="2026-01-31"), snap=SNAP, rows=[nov, jan])
    check("(3) thieu thang giua (12/2025, nhu TMS that) -> API", is_api_sau_kho(r))
    r = H.run(H.splan(tid, gb, frm="2025-11-01", to="2026-01-31"), snap=SNAP, rows=[nov, dec])
    check("(3) thieu thang cuoi -> API", is_api_sau_kho(r))
    r = H.run(H.splan(tid, gb, frm="2025-11-01", to="2026-01-31"), snap=SNAP, rows=[nov, dec, jan])
    check("(3) du ca 3 thang -> kho (dot bien: cong khong chan nham)", is_kho(r))
    out = H.respond(H.splan(tid, gb, frm="2025-11-01", to="2026-01-31"), r[0])["data"] if is_kho(r) else []
    check("(3) ... so kho = 3 lenh %r" % ([x.get("orderCount") for x in out],),
          [x.get("orderCount") for x in out] == [3])
    # DJVN that: kho chi co tu 07/05/2026 -> hoi 04..05/2026 -> API
    djvn_may = [H.prow(date(2026, 5, 7), "D1", "M1", 4, 40, 40, 0)]
    r = H.run(H.splan(tid, gb, factory="DJVN", frm="2026-04-01", to="2026-05-31"), snap="raw_djvn_20261004",
              rows=djvn_may)
    check("(3) DJVN 04..05/2026, kho tu 07/05 -> API", is_api_sau_kho(r))
    r = H.run(H.splan(tid, gb, factory="DJVN", frm="2026-05-01", to="2026-05-31"), snap="raw_djvn_20261004",
              rows=djvn_may)
    check("(3) DJVN chi thang 05/2026 -> kho", is_kho(r))
    # don vi: ham thang thieu
    check("(3) _dw_months_missing", maa._dw_months_missing(date(2025, 12, 15), date(2026, 2, 1),
                                                            ["2025-12-31", date(2026, 2, 1)]) == ["2026-01"])
    check("(3) _dw_months_missing du -> []", maa._dw_months_missing(date(2026, 8, 1), date(2026, 8, 31),
                                                                     ["2026-08-31"]) == [])


def main():
    mes_gateway.request = H.MES.request
    dw_reader._run = H.KHO.run
    try:
        H.env()
        case_scope()
        case_tact()
        case_coverage()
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
