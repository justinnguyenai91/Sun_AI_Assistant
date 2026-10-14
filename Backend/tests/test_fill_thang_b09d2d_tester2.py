# -*- coding: utf-8 -*-
"""B09d2d tester vong 2 — kiem ban sua 4cecde4 cua _fill_missing_periods / _zero_month_row (khong Groq / MES / sun_dw).

  (1) 3 loi vong 1 da het qua ca pipeline (_response_phase -> _fill_missing_periods), API + kho:
      year dong dien != 0; order_by month desc giu giam; dong loi chi co defectDate -> khong bia dong 0
  (2) group_by [year, month, line] / [quarter, month] / "year,month": dong dien year dung nam, quarter/line None,
      dong that giu nguyen tung gia tri
  (3) THU TU: dong that sau khi dien giu dung thu tu _response_phase da sap (order_by month khong direction /
      "descending" / None -> _apply_order_by mac dinh desc), month None van cuoi
  (4) order_by cot khac month -> B65-1 (B09d2dv): van dien, dong that giu thu tu
  (5) du lieu lan: mot phan dong co month, mot phan chi co defectDate -> tong giu nguyen, dong khong thang cuoi
  (6) ranh nam: 11/2025..02/2026 thieu 12+01 (asc + desc), 12/2024..02/2025 thieu 01/2025; year dung nam
  (7) DJVN1: factoryCode giu tu khuon; khoa year bien the ("Year", " year", chuoi, None)
  (8) cau rong: data [] -> khong dien, duong cu bao "Chua co du lieu" (subprocess, env gia)

Chay:  python tests/test_fill_thang_b09d2d_tester2.py   (tu thu muc Backend)
"""
import copy
import os
import subprocess
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import test_fill_thang_b09d2d_tester as T  # noqa: E402  (bo gia + du lieu; main() khong chay)
from app.planner.planner import Planner  # noqa: E402

C = T.C
PO = "/productionOrder/search"

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def is_fill(r):
    """Dong dien: moi cot so luong = 0 va khong co cot so luong nao khac 0."""
    return isinstance(r, dict) and all(not r.get(k) for k in ("totalPlanQty", "totalActualQty", "totalDefectQty",
                                                                  "defectQty", "inputQty"))


def real(rows):
    return [r for r in rows if not is_fill(r)]


def tong(rows, k="totalActualQty"):
    return sum(float(r.get(k) or 0) for r in rows if isinstance(r, dict))


# ---------------------------------------------------------------- (1) 3 loi vong 1
def case_v1(P=Planner):
    for nguon, rows in (("API", T.API), ("KHO", T.KHO)):
        for gb in (["year", "month"], ["month", "year"], "year,month"):
            p = T.plan(gb, "2025-10-01", "2026-01-31")
            out = T.full(P, p, rows)["data"]
            d = {r.get("month"): r for r in out}
            check("(1) %s %r: co dong 12" % (nguon, gb), "2025-12" in d)
            check("(1) %s %r: year dong 12 = 2025 (khong 0) %r" % (nguon, gb, d.get("2025-12", {}).get("year")),
                  d.get("2025-12", {}).get("year") == 2025)
            check("(1) %s %r: year dong 01 = 2026" % (nguon, gb), d.get("2026-01", {}).get("year") == 2026)
        p = T.plan(["month"], "2025-10-01", "2026-01-31", order_by={"field": "month", "direction": "desc"})
        check("(1) %s desc: 01,12,11,10" % nguon,
              T.months(T.full(P, p, rows)["data"]) == ["2026-01", "2025-12", "2025-11", "2025-10"])
    # dong loi /process-defect: khoang 07..09/2026, loi that 08; khong bia dong thang nao
    for gb in ("month", ["month"], ["month", "line"]):
        p = dict(T.plan(gb, "2026-07-01", "2026-09-30"), endpoint="/process-defect")
        r = T.resp(P, p, T.DEF)
        out = P(None, None, None)._fill_missing_periods({"data": copy.deepcopy(r), "count": len(r)}, p)["data"]
        check("(1) loi %r: khong them dong (%d -> %d)" % (gb, len(r), len(out)), len(out) == len(r))


# ---------------------------------------------------------------- (2) group_by nhieu chieu
def case_dims(P=Planner):
    for nguon, rows in (("API", T.API), ("KHO", T.KHO)):
        for gb in (["year", "month", "line"], ["line", "year", "month"], ["quarter", "month"], ["Year", "MONTH"]):
            p = T.plan(gb, "2025-10-01", "2026-01-31")
            r0 = T.resp(P, p, rows)
            out = T.full(P, p, rows)["data"]
            fill = [x for x in out if x.get("month") == "2025-12"]
            check("(2) %s %r: dung 1 dong 12" % (nguon, gb), len(fill) == 1)
            f = fill[0] if fill else {}
            if "year" in f:
                check("(2) %s %r: year 12 = 2025" % (nguon, gb), f["year"] == 2025)
            for k in ("quarter", "lineCode", "lineName", "avgTactTime", "plan_attainment_percent"):
                if k in f:
                    check("(2) %s %r: %s dong 12 None (=%r)" % (nguon, gb, k, f[k]), f[k] is None)
            for k in ("totalPlanQty", "totalActualQty", "totalDefectQty"):
                if k in f:
                    check("(2) %s %r: %s dong 12 = 0" % (nguon, gb, k), f[k] == 0)
            check("(2) %s %r: dong that giong het truoc dien" % (nguon, gb),
                  sorted(map(repr, real(out))) == sorted(map(repr, r0)))
            check("(2) %s %r: tong thuc te giu nguyen" % (nguon, gb), tong(out) == tong(r0))


# ---------------------------------------------------------------- (3) thu tu
def _order_ok(P, p, rows, ten):
    r0 = T.resp(P, p, rows)
    out = T.full(P, p, rows)["data"]
    check("%s: thu tu dong that giu nhu _response_phase %s -> %s" % (ten, T.months(r0), T.months(out)),
          T.months(real(out)) == T.months(r0))
    return r0, out


def case_order(P=Planner):
    for nguon, rows in (("API", T.API), ("KHO", T.KHO)):
        # _apply_order_by: direction thieu / None / khac "asc" -> giam dan
        for ob in ({"field": "month"}, {"field": "month", "direction": None}, {"field": "month", "direction": ""},
                   {"field": "month", "direction": "descending"}, {"field": "month", "direction": "DESC"},
                   {"field": "month", "direction": "desc"}, {"field": "month", "direction": "asc"},
                   {"field": "month", "direction": "ASC"}):
            p = T.plan(["month"], "2025-10-01", "2026-01-31", order_by=ob)
            _r0, out = _order_ok(P, p, rows, "(3) %s %r" % (nguon, ob))
            m = T.months(out)
            check("(3) %s %r: dong 12 nam giua 11 va 01 %r" % (nguon, ob, m),
                  "2025-12" in m and abs(m.index("2025-12") - m.index("2025-11")) == 1
                  and abs(m.index("2025-12") - m.index("2026-01")) == 1)
        # month None + desc: None van cuoi
        rows2 = list(rows) + ([C.po(9, "L1", "M1", "", 5, 5, 1)] if nguon == "API" else [C.krow("", "L1", "M1", 1.0, 5, 5)])
        for ob in ({"field": "month", "direction": "desc"}, {"field": "month", "direction": "asc"}):
            for gb in (["month"], ["year", "month", "line"]):
                p = T.plan(gb, "2025-10-01", "2026-01-31", order_by=ob)
                out = T.full(P, p, rows2)["data"]
                m = T.months(out)
                check("(3) %s %r %r month None: o cuoi %r" % (nguon, gb, ob, m), m and not m[-1])
                co = [x for x in m if x]
                check("(3) %s %r %r: thang co gia tri dung chieu %r" % (nguon, gb, ob, co),
                      co == sorted(co, reverse=ob["direction"] == "desc"))
                check("(3) %s %r %r: tong thuc te giu" % (nguon, gb, ob), tong(out) == tong(T.resp(P, p, rows2)))


# ---------------------------------------------------------------- (4) order_by cot khac
def case_other(P=Planner):
    for nguon, rows in (("API", T.API), ("KHO", T.KHO)):
        for ob in ({"field": "totalActualQty", "direction": "desc"}, {"field": "totalPlanQty", "direction": "asc"},
                   {"field": "plan_attainment_percent"}, {"field": "lineCode", "direction": "asc"}):
            p = T.plan(["month", "line"], "2025-10-01", "2026-01-31", order_by=ob)
            r0 = T.resp(P, p, rows)
            out = T.full(P, p, rows)["data"]
            # B65-1 (B09d2dv): khong limit -> dien thang 12 (moi line 1 dong la khuon -> 1 dong dien), dong that
            # giu nguyen thu tu va gia tri cua _response_phase, tong khong doi.
            check("(4) %s %r: dien 12, dong that giu thu tu %s" % (nguon, ob, T.months(out)),
                  "2025-12" in T.months(out) and repr(real(out)) == repr(real(r0)) and tong(out) == tong(r0))


# ---------------------------------------------------------------- (5) du lieu lan
def case_mixed(P=Planner):
    fill = lambda rows, p: P(None, None, None)._fill_missing_periods(  # noqa: E731
        {"data": copy.deepcopy(rows), "count": len(rows)}, p)["data"]
    rows = [{"month": "2025-10", "lineCode": "L1", "defectQty": 5},
            {"month": None, "defectDate": "2025-12-03", "lineCode": "L2", "defectQty": 7},
            {"month": "2026-01", "lineCode": "L1", "defectQty": 2},
            {"defectDate": "2025-11-04", "lineCode": "L1", "defectQty": 1}]
    for ob in (None, {"field": "month", "direction": "desc"}):
        p = {"endpoint": "/process-defect", "group_by": ["month", "line"], "from": "2025-10-01", "to": "2026-01-31",
             "filters": {"factoryCode": "FAC01"}}
        if ob:
            p["order_by"] = ob
        out = fill(rows, p)
        check("(5) lan %r: tong loi giu 15" % (ob,), tong(out, "defectQty") == 15)
        m = T.months(out)
        check("(5) lan %r: dong khong thang o cuoi %r" % (ob, m), m[-2:] == [None, None])
        check("(5) lan %r: khong trung thang that" % (ob,), m.count("2025-10") == 1 and m.count("2026-01") == 1)
        check("(5) lan %r: dong that defectDate giu nguyen" % (ob,),
              sum(1 for r in out if r.get("defectDate")) == 2)


# ---------------------------------------------------------------- (6) ranh nam
def case_year_edge(P=Planner):
    for nguon, mk in (("API", lambda i, d, a: C.po(i, "L1", "M1", d, a, a, 10)),
                      ("KHO", lambda i, d, a: C.krow(d, "L1", "M1", 1.0, a, a))):
        rows = [mk(1, "2025-11-30", 100), mk(2, "2026-02-01", 50)]
        for ob, want in ((None, ["2025-11", "2025-12", "2026-01", "2026-02"]),
                         ({"field": "month", "direction": "desc"}, ["2026-02", "2026-01", "2025-12", "2025-11"])):
            kw = {"order_by": ob} if ob else {}
            p = T.plan(["year", "month"], "2025-11-01", "2026-02-28", **kw)
            out = T.full(P, p, rows)["data"]
            check("(6) %s %r: thu tu %r" % (nguon, ob, T.months(out)), T.months(out) == want)
            d = {r["month"]: r for r in out}
            check("(6) %s %r: year 12=2025, 01=2026" % (nguon, ob),
                  d.get("2025-12", {}).get("year") == 2025 and d.get("2026-01", {}).get("year") == 2026)
            check("(6) %s %r: tong 150" % (nguon, ob), tong(out) == 150)
        rows = [mk(1, "2024-12-31", 10), mk(2, "2025-02-01", 20)]
        p = T.plan(["year", "month"], "2024-12-01", "2025-02-28")
        out = T.full(P, p, rows)["data"]
        d = {r["month"]: r for r in out}
        check("(6) %s 12/2024..02/2025: dien 01/2025 year 2025" % nguon, d.get("2025-01", {}).get("year") == 2025)
        check("(6) %s: 31/12/2024 thuoc 2024-12" % nguon, d.get("2024-12", {}).get("totalActualQty") == 10)


# ---------------------------------------------------------------- (7) DJVN1, bien the khoa year
def case_factory(P=Planner):
    fill = lambda rows, p: P(None, None, None)._fill_missing_periods(  # noqa: E731
        {"data": copy.deepcopy(rows), "count": len(rows)}, p)["data"]
    p = {"endpoint": PO, "group_by": ["year", "month"], "from": "2026-04-01", "to": "2026-06-30",
         "filters": {"factoryCode": "DJVN1"}}
    for yk, yv, want in (("year", 2026, 2026), ("Year", 2026, 2026), (" year", 2026, 2026), ("year", "2026", "2026"),
                         ("year", 2026.0, 2026)):
        rows = [{"factoryCode": "DJVN1", yk: yv, "month": "2026-05", "totalActualQty": 160},
                {"factoryCode": "DJVN1", yk: yv, "month": "2026-06", "totalActualQty": 4003524}]
        out = fill(rows, p)
        f = [r for r in out if r["month"] == "2026-04"]
        check("(7) DJVN1 %r=%r: co dong 04" % (yk, yv), len(f) == 1)
        f = f[0] if f else {}
        check("(7) DJVN1 %r=%r: factoryCode DJVN1" % (yk, yv), f.get("factoryCode") == "DJVN1")
        check("(7) DJVN1 %r=%r: year = %r (=%r)" % (yk, yv, want, f.get(yk)), f.get(yk) == want and f.get(yk) != 0)
        check("(7) DJVN1 %r=%r: so that giu" % (yk, yv), tong(out) == 4003684)
        check("(7) DJVN1 %r=%r: thu tu tang" % (yk, yv), T.months(out) == ["2026-04", "2026-05", "2026-06"])


# ---------------------------------------------------------------- (8) cau rong
def case_empty(P=Planner):
    for nguon in ("API", "KHO"):
        for gb in (["month"], ["year", "month", "line"], "month"):
            p = T.plan(gb, "2025-10-01", "2026-01-31")
            out = T.full(P, p, [])
            check("(8) %s %r rong: data [] count 0" % (nguon, gb), out.get("data") == [] and not out.get("count"))
    env = dict(os.environ, BACKEND="groq", API_KEYS="x", RATE_LIMIT="10", ALLOW_ORIGINS="x", PORT="1",
               GROQ_API_KEY="", MES_BASE_URL="http://127.0.0.1:9")
    code = ("import sys; sys.path.insert(0,'tests'); import test_fill_thang_b09d2d_tester as T\n"
            "from app.app import _empty_result_message as E\n"
            "p=T.plan(['month'],'2025-10-01','2026-01-31'); print('VI|'+E(p,'vi')); print('EN|'+E(p,'en'))\n")
    try:
        r = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=env, capture_output=True, text=True,
                           timeout=180)
        lines = {ln.split("|", 1)[0]: ln.split("|", 1)[1] for ln in r.stdout.splitlines() if "|" in ln}
    except Exception as e:  # noqa: BLE001
        lines = {}
        print("loi subprocess", e)
    check("(8) cau rong: bao 'Chua co du lieu' %r" % lines.get("VI"), "Chưa có dữ liệu" in lines.get("VI", ""))
    check("(8) cau rong: tieng Anh 'No ... data' %r" % lines.get("EN"), "No " in lines.get("EN", ""))


CASES = (case_v1, case_dims, case_order, case_other, case_mixed, case_year_edge, case_factory, case_empty)


def main():
    for fn in CASES:
        try:
            fn(Planner)
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            check("%s vo %r" % (fn.__name__, e), False)
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
