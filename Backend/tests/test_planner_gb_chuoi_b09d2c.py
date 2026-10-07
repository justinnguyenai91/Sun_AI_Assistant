# -*- coding: utf-8 -*-
"""B09d2c — group_by chuoi mot chieu ("month", "date", "week", "model", "processType") cua template
/productionOrder/search phai ra dong gop, khong ra dong tho.

Truoc B09d2c: _normalize_group_by giu "month" la chuoi -> khong vao nhanh "line" lan nhanh list -> tra dong tho
(API 77 dong lenh, kho 70 dong ngay x line x model). Dung lai bo gia cua test_dw_month_b09d2 (MES gia + kho gia);
khong goi Groq / MES / sun_dw.

Chay:  python tests/test_planner_gb_chuoi_b09d2c.py   (tu thu muc Backend)
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import test_dw_month_b09d2 as H  # noqa: E402  (boc lai sys.stdout utf-8)
from app.adapters import dw_reader, mes_gateway  # noqa: E402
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


PO = "/productionOrder/search"
DEF_EP = "/process-defect/search-v2"


def po(pid, line, model, d, plan, actual, tact, proc="P1"):
    r = H.api_po(pid, line, model, d, plan, actual, 0, tact)
    r["process"] = {"code": proc, "name": "Cong doan " + proc}
    return r


# API: 3 lenh 2026-08 (hai lenh cung ngay 03) + 1 lenh 2026-09. Thang 08: plan 160, actual 145.
API = [po(1, "L1", "M1", "2026-08-03", 100, 90, 30, "P1"),
       po(2, "L1", "M2", "2026-08-03", 50, 50, 60, "P2"),
       po(3, "L2", "M1", "2026-08-20", 10, 5, None, "P1"),
       po(4, "L2", "M1", "2026-09-02", 40, 44, 20, "P1")]


def krow(d, line, model, n, plan, actual):
    return {"planDate": d, "lineCode": line, "modelCode": model, "planQty": float(plan), "actualQty": float(actual),
            "defectQty": 0.0, "poCount": n}


# Kho cung du lieu, da gop ngay x line x model: 08/03 L1 gom 2 lenh (M1+M2 tach model) -> tong po_count 08 = 3
KHO = [krow("2026-08-03", "L1", "M1", 1.0, 100, 90),
       krow("2026-08-03", "L1", "M2", 1.0, 50, 50),
       krow("2026-08-20", "L2", "M1", 1.0, 10, 5),
       krow("2026-09-02", "L2", "M1", 1.0, 40, 44)]
# Kho gop manh hon: 08 chi con 1 dong 3 lenh -> trung binh ty le tung dong se lech, tong/tong thi khong
KHO_GOP = [krow("2026-08-03", "L1", "M1", 3.0, 160, 145),
           krow("2026-09-02", "L2", "M1", 1.0, 40, 44)]


def plan(tid, gb, frm="2026-08-01", to="2026-09-30", factory="TMS"):
    return H.splan(tid, gb, factory=factory, frm=frm, to=to)


def full(p, rows):
    """Nhu Planner.run: _response_phase roi _fill_missing_periods."""
    pl = Planner(None, None, maa.ApiDataAdapter())
    return pl._fill_missing_periods(pl._response_phase([dict(r) for r in rows], p), p)["data"]


def by_month(rows):
    return {r.get("month"): r for r in rows}


def clean(rows):
    return not any(k.startswith("__") or k == "sumTactTime" for r in rows for k in r)


def pct(r):
    return r.get("plan_attainment_percent")


# ---------------------------------------------------------------- (1) prod.achievement.month: chuoi = list
def case_month():
    p_s, p_l = plan("prod.achievement.month", "month"), plan("prod.achievement.month", ["month"])
    check("(1) plan giu endpoint %r / group_by chuoi %r" % (p_s.get("endpoint"), p_s.get("group_by")),
          p_s.get("endpoint") == PO and p_s.get("group_by") == "month")
    for ten, rows in (("API", API), ("kho", KHO), ("kho gop", KHO_GOP)):
        s, lst = full(p_s, rows), full(p_l, rows)
        check("(1) %s: 'month' ra 2 dong %r" % (ten, [r.get("month") for r in s]),
              [r.get("month") for r in s] == ["2026-08", "2026-09"])
        check("(1) %s: 'month' == ['month']" % ten, s == lst)
        m = by_month(s)
        a, b = m.get("2026-08", {}), m.get("2026-09", {})
        check("(1) %s: 08 plan 160 actual 145, 09 plan 40 actual 44 %r" % (ten, (a, b)),
              a.get("totalPlanQty") == 160.0 and a.get("totalActualQty") == 145.0
              and b.get("totalPlanQty") == 40.0 and b.get("totalActualQty") == 44.0)
        # % dat = tong actual / tong plan (145/160 = 90.625), khong trung binh ty le tung dong
        check("(1) %s: %% dat 08 tu tong %r" % (ten, pct(a)), pct(a) is not None and abs(pct(a) - 90.625) < 0.01)
        check("(1) %s: %% dat 09 = 110 %r" % (ten, pct(b)), pct(b) is not None and abs(pct(b) - 110.0) < 0.01)
        check("(1) %s: khong lo __*/sumTactTime" % ten, clean(s))
        if ten == "API":
            # B09d4b (doi co chu dich): lenh thieu tact khong vao mau -> (30+60)/2 (cu: (30+60+0)/3 = 30)
            check("(1) API: avgTactTime 08 = (30+60)/2 chi lenh co tact %r" % a.get("avgTactTime"),
                  a.get("avgTactTime") == 45.0)
        else:
            check("(1) %s: avgTactTime None moi dong" % ten, all(r.get("avgTactTime") is None for r in s))
    # API vs kho cung so; so lenh kho (tong poCount) = so dong API moi thang
    api, kho, gop = (by_month(full(p_s, x)) for x in (API, KHO, KHO_GOP))
    keys = ("totalPlanQty", "totalActualQty", "totalDefectQty", "plan_attainment_percent")
    check("(2) API == kho == kho gop o tung thang",
          all(api[m].get(k) == kho[m].get(k) == gop[m].get(k) for m in ("2026-08", "2026-09") for k in keys))
    for rows in (KHO, KHO_GOP):
        for m in ("2026-08", "2026-09"):
            n_api = sum(1 for r in API if r["planDate"].startswith(m))
            n_kho = sum(r["poCount"] for r in rows if r["planDate"].startswith(m))
            check("(2) so lenh %s: kho %r == API %r" % (m, n_kho, n_api), n_kho == n_api)


# ---------------------------------------------------------------- (3) 4 template con lai: chuoi = list, dong gop
def case_templates():
    cases = (("prod.stat.process", "processType", "processTypeCode", ["P1", "P2"]),
             ("prod.trend.daily", "date", "date", ["2026-08-03", "2026-08-20", "2026-09-02"]),
             ("prod.summary.week", "week", "week", ["2026-W32", "2026-W34", "2026-W36"]),
             ("prod.compare.models", "model", "modelCode", ["M1", "M2"]))
    for tid, gb, col, want in cases:
        p_s, p_l = plan(tid, gb), plan(tid, [gb])
        check("(3) %s: endpoint %r" % (tid, p_s.get("endpoint")), p_s.get("endpoint") == PO)
        s, lst = full(p_s, API), full(p_l, API)
        check("(3) %s: chuoi == list" % tid, s == lst)
        got = sorted((r.get(col) for r in s), key=str)
        check("(3) %s: dong gop theo %s %r" % (tid, col, got), got == want)
        check("(3) %s: khong con cot tho poId/planDate" % tid,
              not any("poId" in r or "planDate" in r for r in s) and clean(s))
        check("(3) %s: tong plan giu nguyen 200" % tid, sum(r.get("totalPlanQty") or 0 for r in s) == 200.0)
    # model: M1 gom 3 lenh (100 + 10 + 40), M2 50
    m = {r.get("modelCode"): r for r in full(plan("prod.compare.models", "model"), API)}
    check("(3) model M1 plan 150, M2 50", m["M1"]["totalPlanQty"] == 150.0 and m["M2"]["totalPlanQty"] == 50.0)
    # duong kho cua ngay: 08-03 gom 2 dong kho -> 1 dong
    d = {r.get("date"): r for r in full(plan("prod.trend.daily", "date"), KHO)}
    check("(3) kho date 08-03: 1 dong plan 150", d.get("2026-08-03", {}).get("totalPlanQty") == 150.0 and len(d) == 3)


# ---------------------------------------------------------------- (4) hoi quy: line + /process-defect giu nguyen
DEF = [{"line": {"code": "L1", "name": "Ten L1"}, "model": {"code": "M1"}, "symptom": {"code": "S1", "name": "Tray"},
        "defectQty": 3, "inputQty": 100, "workDate": "2026-08-03"},
       {"line": {"code": "L2", "name": "Ten L2"}, "model": {"code": "M2"}, "symptom": {"code": "S2", "name": "Mop"},
        "defectQty": 1, "inputQty": 50, "workDate": "2026-08-04"}]


def case_regress():
    for rows in (API, KHO):
        s, lst = full(plan("prod.stat.line", "line"), rows), full(plan("prod.stat.line", ["line"]), rows)
        check("(4) prod.stat.line 'line' == ['line'] (nhanh line)", s == lst and "orderCount" in (s[0] if s else {}))
    from app.planner.query_builder import QueryBuilder
    for tid, gb in (("quality.defect.symptom.pareto", "symptom"), ("quality.defect_rate.model", "model")):
        p = QueryBuilder().build({"entity": "quality", "action": "statistic", "group_by": gb, "template_id": tid,
                                  "filters": {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-31"},
                                  "metrics": None})
        check("(4) %s endpoint process-defect, group_by chuoi" % tid,
              p.get("endpoint") == DEF_EP and p.get("group_by") == gb)
        out = full(p, DEF)
        # B09d2b se lo; o day phai giu dong tho nhu truoc (dua vao nhanh list co the ra mot dong toan 0)
        check("(4) %s: van dong tho (2 dong, con symptom/workDate)" % tid,
              len(out) == 2 and all("symptom" in r and "workDate" in r for r in out))


# ---------------------------------------------------------------- (5) ca bien
def case_edges():
    ref = full(plan("prod.achievement.month", ["month"]), API)
    for gb in (" month ", "\xa0month\xa0", "month\t"):
        check("(5) group_by %r == ['month']" % gb, full(plan("prod.achievement.month", gb), API) == ref)
    # ZWSP / hoa: strip khong bo -> chieu la, xu ly y nhu list cung gia tri (khong chuan hoa them o viec nay)
    for gb in ("\u200bmonth", "Month"):
        check("(5) group_by %r == [%r] (cung luat voi list)" % (gb, gb),
              full(plan("prod.achievement.month", gb), API) == full(plan("prod.achievement.month", [gb]), API))
    # API rong: chuoi == list (deu di qua _fill_missing_periods nhu cu)
    check("(5) du lieu rong: 'month' == ['month']",
          full(plan("prod.achievement.month", "month"), []) == full(plan("prod.achievement.month", ["month"]), []))
    # "" / None: giu nhu cu (dong tho) khi plan khong qua QueryBuilder (QueryBuilder se dien 'month' cua template)
    for gb in ("", None, "   "):
        out = full({"endpoint": PO, "group_by": gb}, API)
        check("(5) group_by %r -> dong tho nhu cu (%d dong)" % (gb, len(out)), len(out) == 4 and "poId" in out[0])
    check("(5) QueryBuilder: group_by '' -> 'month' cua template",
          plan("prod.achievement.month", "").get("group_by") == "month")
    # "month,line" da la list tu truoc
    check("(5) 'month,line' == ['month','line']",
          full(plan("prod.achievement.month", "month,line"), API)
          == full(plan("prod.achievement.month", ["month", "line"]), API))
    # Plan ep template_id thieu endpoint: giu chuoi nhu cu (ghi trong bao cao coder)
    out = full({"group_by": "month"}, API)
    check("(5) khong endpoint: giu dong tho nhu cu", len(out) == 4 and "poId" in out[0])
    # endpoint khac (process-defect) voi 'month' chuoi: khong doi
    out = full({"endpoint": DEF_EP, "group_by": "month"}, API)
    check("(5) endpoint process-defect + 'month': khong doi", len(out) == 4 and "poId" in out[0])

    # Thang thieu dien 0, khong chep so thang khac (khuon = rows[0] la thang 08)
    p = plan("prod.achievement.month", "month", frm="2026-06-01", to="2026-09-30")
    for ten, rows in (("API", API), ("kho", KHO)):
        m = by_month(full(p, rows))
        check("(5) %s: 06..09 du 4 thang %r" % (ten, sorted(m)), sorted(m) == ["2026-06", "2026-07", "2026-08", "2026-09"])
        z = m.get("2026-07", {})
        check("(5) %s: thang 07 thieu = 0 %r" % (ten, z),
              z.get("totalPlanQty") == 0 and z.get("totalActualQty") == 0 and z.get("totalDefectQty") == 0)
        check("(5) %s: thang 08 giu 160/145" % ten,
              m["2026-08"].get("totalPlanQty") == 160.0 and m["2026-08"].get("totalActualQty") == 145.0)
        check("(5) %s: khong lo __* sau khi dien" % ten, clean(list(m.values())))

    # planDate rong / 'Invalid Date' -> month None, khong gop vao 08
    for bad in ("", "Invalid Date", None):
        for ten, extra in (("API", dict(po(9, "L1", "M1", "x", 1000, 1000, 10), planDate=bad)),
                           ("kho", dict(krow("x", "L1", "M1", 2.0, 1000, 1000), planDate=bad))):
            m = by_month(full(plan("prod.achievement.month", "month"), API + [extra]))
            check("(5) %s planDate %r: 08 van 160, dong le month None plan 1000 %r" % (ten, bad, sorted(m, key=str)),
                  m["2026-08"].get("totalPlanQty") == 160.0 and m.get(None, {}).get("totalPlanQty") == 1000.0)

    # poCount NaN / inf / am: khong vo, cong so luong van dung, chuoi == list
    for n in (float("nan"), float("inf"), -2.0):
        rows = [dict(KHO[0], poCount=n)] + KHO[1:]
        s = full(plan("prod.achievement.month", "month"), rows)
        lst = full(plan("prod.achievement.month", ["month"]), rows)
        a = by_month(s).get("2026-08", {})
        check("(5) poCount %r: khong vo, 08 plan 160" % n, a.get("totalPlanQty") == 160.0 and clean(s))
        check("(5) poCount %r: chuoi == list" % n, repr(s) == repr(lst))

    # Plan = 0 -> % dat None (khong chia cho 0, khong 0%)
    rows = [krow("2026-08-03", "L1", "M1", 1.0, 0, 5)]
    a = by_month(full(plan("prod.achievement.month", "month", to="2026-08-31"), rows)).get("2026-08", {})
    check("(5) plan 0 -> %% dat None %r" % pct(a), a.get("totalActualQty") == 5.0 and pct(a) is None)


# ---------------------------------------------------------------- (6) cong kho that (MES gia + kho gia)
def case_gate():
    # Thang da dong TMS: kho -> 1 dong 2026-08 tong DW_ROWS (plan 1000, actual 920)
    p = H.splan("prod.achievement.month", "month")
    rows, checks, fetches, pcalls, notes = H.run(p, snap="raw_tms_20261004")
    check("(6) TMS 08 'month' -> kho", isinstance(rows, list) and not fetches and len(pcalls) == 1)
    out = full(p, rows) if isinstance(rows, list) else []
    check("(6) kho: 1 dong 2026-08 plan 1000 actual 920 %% 92 %r" % out,
          len(out) == 1 and out[0].get("month") == "2026-08" and out[0].get("totalPlanQty") == 1000.0
          and out[0].get("totalActualQty") == 920.0 and out[0].get("plan_attainment_percent") == 92.0
          and out[0].get("avgTactTime") is None and clean(out))
    # Vat sang thang mo -> API (H.API_ROWS deu 08: plan 200, actual 189), thang 09 dien 0
    p = H.splan("prod.achievement.month", "month", to="2026-09-05")
    rows, checks, fetches, pcalls, notes = H.run(p, snap="raw_tms_20260930")
    check("(6) vat sang thang mo -> API", isinstance(rows, list) and len(fetches) == 1 and not pcalls)
    m = by_month(full(p, rows) if isinstance(rows, list) else [])
    check("(6) API: 08 plan 200 actual 189, 09 = 0 %r" % sorted(m),
          m.get("2026-08", {}).get("totalPlanQty") == 200.0 and m.get("2026-08", {}).get("totalActualQty") == 189.0
          and m.get("2026-09", {}).get("totalPlanQty") == 0)
    # DJVN da dong -> kho ma goc DJVN1; DJVN1 (MES TEST) -> API
    p = H.splan("prod.achievement.month", "month", factory="DJVN")
    rows, checks, fetches, pcalls, notes = H.run(p, snap="raw_djvn_20260902")
    out = full(p, rows) if isinstance(rows, list) else []
    check("(6) DJVN 08 -> kho DJVN1, 1 dong 1000/920",
          pcalls and pcalls[0][0] == "DJVN1" and len(out) == 1 and out[0].get("totalPlanQty") == 1000.0)
    p = H.splan("prod.achievement.month", "month", factory="DJVN1")
    rows, checks, fetches, pcalls, notes = H.run(p)
    out = full(p, rows) if isinstance(rows, list) else []
    check("(6) DJVN1 (MES TEST) -> API, 1 dong 08 plan 200",
          not pcalls and len(fetches) == 1 and len(out) == 1 and out[0].get("totalPlanQty") == 200.0)


def main():
    mes_gateway.request = H.MES.request
    dw_reader._run = H.KHO.run
    try:
        H.env()
        case_month()
        case_templates()
        case_regress()
        case_edges()
        case_gate()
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
