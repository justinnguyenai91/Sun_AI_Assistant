# -*- coding: utf-8 -*-
"""B09d2d — _fill_missing_periods: dong dien thang thieu + chuan hoa group_by lenh SX.

- Dong dien: 1 dong/thang, chi thang <= thang hien tai; giu month (+ factoryCode), so luong = 0, ty le / trung binh
  = None, khong chep lineCode/modelCode/date/chuoi; du khoa nhu khuon (bang khong lech cot).
- Sap tang dan theo thang, month None cuoi, khong TypeError. So theo TAP thang (thang lech UTC).
- Co limit / order_by cot khac month -> B65-1 (B09d2dv): dien vao bang truoc cat roi sap + cat lai.
- data co None / chuoi / so -> bo qua, tong khong doi.
- "Month", "MONTH", ZWSP/BOM/NBSP == "month" cho /productionOrder/search; /process-defect giu nguyen.
- Dot bien: tat dong dat None / quay lai dem so thang -> bo kiem phai bat duoc.

Khong goi Groq / MES / sun_dw (bo gia cua test_dw_month_b09d2). Chay:  python tests/test_fill_thang_b09d2d.py  (tu Backend)
"""
import asyncio
import os
import re
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import test_planner_gb_chuoi_b09d2c as C  # noqa: E402  (bo gia + du lieu; main() khong chay)
from app import response_blocks  # noqa: E402
from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.dw import gio_vn  # noqa: E402  (B61: 'hom nay' cua app la ngay VN)
from app.adapters import mes_api_adapter as maa  # noqa: E402
from app.planner import planner as PM  # noqa: E402
from app.planner.planner import Planner  # noqa: E402

H = C.H
fails = 0
total = 0

RATE = ("plan_attainment_percent", "defect_percent", "yield_percent", "avgTactTime")
QTY = ("totalPlanQty", "totalActualQty", "totalDefectQty")
DIMS = ("lineCode", "lineName", "modelCode", "modelName", "date", "week", "line", "model")
TID = "prod.achievement.month"


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def pl():
    return Planner(None, None, maa.ApiDataAdapter())


def full(p, rows):
    x = pl()
    return x._fill_missing_periods(x._response_phase([dict(r) if isinstance(r, dict) else r for r in rows], p), p)


def resp_only(p, rows):
    return pl()._response_phase([dict(r) if isinstance(r, dict) else r for r in rows], p)["data"]


def plan(gb, frm, to, **kw):
    p = C.plan(TID, gb, frm=frm, to=to)
    p.update(kw)
    return p


def months_of(rows):
    return [r.get("month") for r in rows if isinstance(r, dict)]


def ym_add(ym, n):
    y, m = int(ym[:4]), int(ym[5:7]) - 1 + n
    return "%04d-%02d" % (y + m // 12, m % 12 + 1)


# Kho / API 10/2025..01/2026, THIEU thang 12 (giong sun_core FAC01 12/2025 rong)
KHO = [C.krow("2025-10-15", "L1", "M1", 3.0, 300, 270), C.krow("2025-11-03", "L1", "M1", 2.0, 200, 150),
       C.krow("2026-01-05", "L2", "M1", 1.0, 100, 99)]
API = [C.po(1, "L1", "M1", "2025-10-15", 300, 270, 30), C.po(2, "L1", "M1", "2025-11-03", 200, 150, 20),
       C.po(3, "L2", "M1", "2026-01-05", 100, 99, 10)]


def fill_row_ok(z):
    """Dong dien hop le: so luong 0, ty le None, khong chep chieu / chuoi."""
    return (all(z.get(k) == 0 for k in QTY if k in z)
            and all(z.get(k) is None for k in RATE if k in z)
            and all(z.get(k) is None for k in DIMS)
            and all(not isinstance(v, str) for k, v in z.items() if k not in ("month", "factoryCode")))


# ---------------------------------------------------------------- (a) kho + API thieu thang 12
def case_a():
    for ten, rows in (("kho", KHO), ("API", API)):
        for gb in ("month", ["month"], ["month", "line"]):
            p = plan(gb, "2025-10-01", "2026-01-31")
            resp = full(p, rows)
            out = resp["data"]
            z = [r for r in out if r.get("month") == "2025-12"]
            check("(a) %s %r: dung 1 dong thang 12 %r" % (ten, gb, z), len(z) == 1)
            if not z:
                continue
            z = z[0]
            check("(a) %s %r: dong 12 so luong 0, ty le None, khong line/model %r" % (ten, gb, z), fill_row_ok(z))
            check("(a) %s %r: dong 12 du cot nhu khuon" % (ten, gb), list(z) == list(out[0]))
            check("(a) %s %r: thu tu thang %r" % (ten, gb, months_of(out)),
                  months_of(out) == sorted(months_of(out)) and set(months_of(out)) == {
                      "2025-10", "2025-11", "2025-12", "2026-01"})
            check("(a) %s %r: count = so dong" % (ten, gb), resp.get("count") == len(out))
            # thang co du lieu khong bi dong dien dung toi
            m11 = [r for r in out if r.get("month") == "2025-11"]
            check("(a) %s %r: 11 van 200/150" % (ten, gb),
                  sum(r.get("totalPlanQty") or 0 for r in m11) == 200.0
                  and sum(r.get("totalActualQty") or 0 for r in m11) == 150.0)
            # bang render: du cot, cot % van la percent, o dien la o trong (None)
            tb = response_blocks._table_block(out, "t")
            ref = response_blocks._table_block([r for r in out if r.get("month") != "2025-12"], "t")
            check("(a) %s %r: bang du cot giong bang khong dien" % (ten, gb),
                  [c["key"] for c in tb["columns"]] == [c["key"] for c in ref["columns"]]
                  and [c["type"] for c in tb["columns"]] == [c["type"] for c in ref["columns"]])
            zr = [r for r in tb["rows"] if r.get("month") == "2025-12"][0]
            check("(a) %s %r: o %% dong dien trong" % (ten, gb),
                  all(zr.get(k) is None for k in RATE if k in zr))
    # factoryCode cua khuon duoc giu, ten line khong
    x = pl()
    resp = {"data": [{"month": "2025-10", "factoryCode": "FAC01", "lineCode": "L1", "totalPlanQty": 5.0,
                      "yieldRate": 90.0, "scrap_ratio": 0.1, "OA %": 80.0, "defect_ppm": 12.0, "note": "12.5%",
                      "flag": True, "obj": {"a": 1}}], "count": 1}
    p = {"endpoint": C.PO, "group_by": "month", "filters": {"from": "2025-10-01", "to": "2025-11-30"}}
    out = x._fill_missing_periods(resp, p)["data"]
    z = [r for r in out if r.get("month") == "2025-11"]
    check("(a) khuon co factoryCode: 1 dong 11 %r" % z, len(z) == 1)
    if z:
        z = z[0]
        check("(a) dong 11: factoryCode giu, lineCode None, qty 0 %r" % z,
              z.get("factoryCode") == "FAC01" and z.get("lineCode") is None and z.get("totalPlanQty") == 0)
        check("(a) dong 11: Rate/ratio/%%/ppm/'x%%'/bool/dict -> None %r" % z,
              all(z.get(k) is None for k in ("yieldRate", "scrap_ratio", "OA %", "defect_ppm", "note", "flag", "obj")))
    # coder2 (gop B09d2e): response rong -> KHONG dien thang toan 0 (so bia); de rong cho duong sau bao
    # "khong co du lieu".
    p = {"endpoint": C.PO, "group_by": "month", "filters": {"from": "2025-10-01", "to": "2025-11-30",
                                                             "factoryCode": "DJVN1"}}
    out = pl()._fill_missing_periods({"data": [], "count": 0}, p)["data"]
    check("(a) data rong: khong dien dong 0 %r" % out, out == [])


# ---------------------------------------------------------------- (b) top-N: limit / order_by -> khong dien
def case_b():
    ob = {"field": "plan_attainment_percent", "direction": "desc"}
    for ten, rows in (("kho", KHO), ("API", API)):
        p = plan("month", "2025-10-01", "2026-01-31", order_by=ob, limit=3)
        out = full(p, rows)["data"]
        # Chi kiem fill khong dung toi ket qua top-N. Thu tu theo % la viec cua _response_phase (hien sap TRUOC
        # enrich_rows nen % chua co -> khong sap; loi co tu truoc, ghi bao cao B09d2d, khong sua o day).
        check("(b) %s order_by %% + limit 3: <= 3 dong, khong co 12, y het response_phase %r"
              % (ten, months_of(out)),
              len(out) <= 3 and "2025-12" not in months_of(out) and repr(out) == repr(resp_only(p, rows)))
        out = full(plan("month", "2025-10-01", "2026-01-31", order_by=ob), rows)["data"]
        # B65-1 (B09d2dv): khong limit -> van dien thang 12; dong dien khong co % -> xuong cuoi bang
        check("(b) %s chi order_by %%: van dien, dong dien o cuoi %r" % (ten, months_of(out)),
              months_of(out)[-1:] == ["2025-12"])
        out = full(plan("month", "2025-10-01", "2026-01-31", limit="3"), rows)["data"]
        check("(b) %s chi limit '3': khong dien" % ten, "2025-12" not in months_of(out))
        out = full(plan("month", "2025-10-01", "2026-01-31", order_by={"field": "Month", "direction": "asc"}),
                   rows)["data"]
        check("(b) %s order_by month: van dien" % ten, "2025-12" in months_of(out))
        out = full(plan("month", "2025-10-01", "2026-01-31", limit=0), rows)["data"]
        check("(b) %s limit 0: van dien" % ten, "2025-12" in months_of(out))


# ---------------------------------------------------------------- (c) ranh nam + thang tuong lai
def case_c():
    rows = [C.po(1, "L1", "M1", "2025-12-31", 10, 9, 1), C.po(2, "L1", "M2", "2026-01-01", 20, 10, 1)]
    out = full(plan("month", "2025-11-01", "2026-02-28"), rows)["data"]
    check("(c) 11/2025..02/2026: 4 thang tang dan %r" % months_of(out),
          months_of(out) == ["2025-11", "2025-12", "2026-01", "2026-02"])
    cur = gio_vn.hom_nay().strftime("%Y-%m")
    frm, to = ym_add(cur, -2), ym_add(cur, 3)
    rows = [C.po(1, "L1", "M1", frm + "-05", 10, 9, 1)]
    out = full(plan("month", frm + "-01", to + "-28"), rows)["data"]
    check("(c) %s..%s: khong dien thang > %s %r" % (frm, to, cur, months_of(out)),
          months_of(out) == [frm, ym_add(cur, -1), cur])


# ---------------------------------------------------------------- (d) planDate hong
def case_d():
    bad = [dict(API[0], planDate=""), dict(API[1], planDate="Invalid Date"), dict(API[2], planDate=None)] + API
    for gb in ("month", ["month", "line"]):
        try:
            out = full(plan(gb, "2025-10-01", "2026-01-31"), bad)["data"]
        except Exception as e:  # noqa: BLE001
            check("(d) %r: khong vo %r" % (gb, e), False)
            continue
        ms = months_of(out)
        real = [m for m in ms if m is not None]
        check("(d) %r: thang tang dan, None cuoi %r" % (gb, ms),
              real == sorted(real) and ms[:len(real)] == real and set(real) == {
                  "2025-10", "2025-11", "2025-12", "2026-01"} and None in ms)
    # month None ngay trong response (khong qua response_phase): truoc day sort vo -> khong sap
    resp = {"data": [{"month": None, "totalPlanQty": 1.0}, {"month": "2025-11", "totalPlanQty": 2.0},
                     {"month": "", "totalPlanQty": 3.0}], "count": 3}
    p = {"endpoint": C.PO, "group_by": ["month"], "filters": {"from": "2025-10-01", "to": "2025-12-31"}}
    out = pl()._fill_missing_periods(resp, p)["data"]
    check("(d) month None/'' trong data: %r" % months_of(out),
          months_of(out)[:3] == ["2025-10", "2025-11", "2025-12"] and set(months_of(out)[3:]) == {None, ""})


# ---------------------------------------------------------------- (e) so theo tap thang
def case_e():
    # 4 thang co du lieu (09 lech UTC + 10, 11, 01) == 4 thang cua khoang 10..01, nhung 12 van thieu
    resp = {"data": [{"month": m, "totalPlanQty": 1.0} for m in ("2025-09", "2025-10", "2025-11", "2026-01")],
            "count": 4}
    p = {"endpoint": C.PO, "group_by": "month", "filters": {"from": "2025-10-01", "to": "2026-01-31"}}
    out = pl()._fill_missing_periods(resp, p)["data"]
    check("(e) so thang bang nhau, 12 van duoc dien %r" % months_of(out), "2025-12" in months_of(out)
          and months_of(out).count("2025-12") == 1)
    rows = [C.po(1, "L1", "M1", "2025-09-30T23:30:00+07:00", 5, 5, 1)] + API
    out = full(plan("month", "2025-10-01", "2026-01-31"), rows)["data"]
    check("(e) API planDate lech mui gio: 12 duoc dien %r" % months_of(out), "2025-12" in months_of(out))


# ---------------------------------------------------------------- (f) data co None / chuoi / so
def case_f():
    dirty = [None, "abc", 5, 1.5, ["x"]] + KHO + [None]
    for gb in ("month", ["month", "line"], "line", ["line"]):
        p = plan(gb, "2025-10-01", "2026-01-31")
        try:
            a, b = full(p, KHO)["data"], full(p, dirty)["data"]
        except Exception as e:  # noqa: BLE001
            check("(f) %r: khong vo %r" % (gb, e), False)
            continue
        check("(f) %r: data ban == data sach" % (gb,), repr(a) == repr(b))
        check("(f) %r: tong plan 600 %r" % (gb, sum(r.get("totalPlanQty") or 0 for r in b)),
              sum(r.get("totalPlanQty") or 0 for r in b) == 600.0)


# ---------------------------------------------------------------- (g) chuan hoa group_by
def case_g():
    ref = full(plan("month", "2025-10-01", "2026-01-31"), KHO)["data"]
    for gb in ("Month", "MONTH", "​month", "﻿month", " month ", " month​", ["Month"],
               ["﻿MONTH​"]):
        out = full(plan(gb, "2025-10-01", "2026-01-31"), KHO)["data"]
        check("(g) %r == 'month'" % (gb,), repr(out) == repr(ref))
    ref = full(plan(["month", "line"], "2025-10-01", "2026-01-31"), KHO)["data"]
    out = full(plan(["MONTH​", " Line"], "2025-10-01", "2026-01-31"), KHO)["data"]
    check("(g) ['MONTH'+ZWSP, NBSP+'Line'] == ['month','line']", repr(out) == repr(ref))
    # camelCase khong bi lower() tron
    ref = full(C.plan("prod.stat.process", "processType"), C.API)["data"]
    out = full(C.plan("prod.stat.process", "PROCESSTYPE​"), C.API)["data"]
    check("(g) 'PROCESSTYPE'+ZWSP == 'processType' %r" % (out[:1],), repr(out) == repr(ref) and out
          and "poId" not in out[0])
    # /process-defect: khong chuan hoa -> 'Month' giu nhu cu (dong tho, khong dien them dong month)
    for gb in ("Month", "​month"):
        p = {"endpoint": C.DEF_EP, "group_by": gb, "from": "2026-08-01", "to": "2026-09-30"}
        check("(g) process-defect %r: khong dien" % gb,
              repr(full(p, C.DEF)["data"]) == repr(resp_only(p, C.DEF)))


# ---------------------------------------------------------------- ca bien (docs/ca-bien-thuong-gap.md)
def case_bien():
    import time
    from app.planner.query_builder import QueryBuilder
    # limit/order_by di qua QueryBuilder that (khong chi dat tay vao plan)
    sp = {"entity": "production", "action": "statistic", "group_by": "month", "metrics": None, "template_id": TID,
          "filters": {"factoryCode": "TMS", "from": "2025-10-01", "to": "2026-01-31"}, "limit": 3,
          "order_by": {"field": "plan_attainment_percent", "direction": "desc"}}
    p = QueryBuilder().build(sp)
    check("(bien) QueryBuilder giu limit/order_by %r" % ((p.get("limit"), p.get("order_by")),),
          p.get("limit") == 3 and isinstance(p.get("order_by"), dict))
    check("(bien) QueryBuilder top-N: khong dien", "2025-12" not in months_of(full(p, KHO)["data"]))
    # So khong huu han o khuon: dong dien khong mang NaN/inf
    resp = {"data": [{"month": "2025-10", "totalPlanQty": float("nan"), "totalActualQty": float("inf"),
                      "plan_attainment_percent": float("nan")}], "count": 1}
    p = {"endpoint": C.PO, "group_by": "month", "filters": {"from": "2025-10-01", "to": "2025-11-30"}}
    z = [r for r in pl()._fill_missing_periods(resp, p)["data"] if r.get("month") == "2025-11"]
    check("(bien) khuon NaN/inf -> dong dien 0/None %r" % z,
          len(z) == 1 and z[0]["totalPlanQty"] == 0 and z[0]["totalActualQty"] == 0
          and z[0]["plan_attainment_percent"] is None)
    # group_by chi co ky tu vo hinh / ky tu dieu khien: khong vo, khong dien
    for gb in ("​", "﻿ ", ["​"], "\x00month", "mo\x00nth"):
        try:
            out = full(plan(gb, "2025-10-01", "2026-01-31"), KHO)["data"]
            ok = "2025-12" not in months_of(out)
        except Exception as e:  # noqa: BLE001
            ok = False
            print("  loi %r" % (e,))
        check("(bien) group_by %r: khong vo, khong dien" % (gb,), ok)
    # Regex cot ty le: khoa dai 5000 ky tu khong treo; khong che du cot so luong
    t0 = time.time()
    hit = PM._RATE_KEY_RE.search("a" * 5000 + "_percen")
    check("(bien) regex khoa dai < 0.5s", time.time() - t0 < 0.5 and hit is None)
    check("(bien) regex: qty/count khong bi coi la ty le",
          not any(PM._RATE_KEY_RE.search(k) for k in ("totalPlanQty", "totalActualQty", "orderCount", "poCount",
                                                       "totalDefectQty", "month")))


# ---------------------------------------------------------------- OEE ghep sau fill khong vo
def case_oee():
    from app.adapters import oee_service

    class FakeOee:
        async def execute(self, plan):
            return [{"line": "L1", "month": "2025-10", "oa_pct": 90.0, "op_pct": 80.0, "oq_pct": 99.0,
                     "oee_pct": 71.3}]

    real = oee_service.get_oee_service
    oee_service.get_oee_service = lambda: FakeOee()
    try:
        p = plan(["month", "line"], "2025-10-01", "2026-01-31")
        p["filters"]["factoryCode"] = "FAC01"
        x = pl()
        resp = x._fill_missing_periods(x._response_phase([dict(r) for r in KHO] + [
            dict(KHO[0], planDate=None)], p), p)
        resp = asyncio.run(x._attach_real_oee(resp, p))
        out = resp["data"]
        z = [r for r in out if r.get("month") == "2025-12"]
        check("(oee) khong vo, dong dien khong co OEE %r" % z, len(z) == 1 and z[0].get("OEE %") is None)
        check("(oee) dong 10/L1 co OEE", any(r.get("month") == "2025-10" and r.get("OEE %") == 71.3 for r in out))
    except Exception as e:  # noqa: BLE001
        check("(oee) khong vo %r" % (e,), False)
    finally:
        oee_service.get_oee_service = real


# ---------------------------------------------------------------- (h) dot bien
def case_mutation():
    global fails, total
    saved = (fails, total)
    real_re, real_zero = PM._RATE_KEY_RE, PM._zero_month_row

    def caught(fn):
        """Chay bo kiem duoi dot bien: phai co it nhat 1 SAI. Khong tinh cac SAI do vao ket qua."""
        global fails, total
        f0 = fails
        import io
        import contextlib
        with contextlib.redirect_stdout(io.StringIO()):
            fn()
        bat = fails > f0
        return bat

    try:
        # Dot bien 1: bo dong dat None cho ty le (regex khong bao gio khop) -> ty le thanh 0
        PM._RATE_KEY_RE = re.compile(r"(?!x)x")
        b1 = caught(case_a)
        PM._RATE_KEY_RE = real_re

        # Dot bien 2: quay lai template.copy() cu (chep lineCode, giu so khong doi)
        def old_zero(template, month):
            z = dict(template)
            z["month"] = month
            return z
        PM._zero_month_row = old_zero
        b2 = caught(case_a)
        PM._zero_month_row = real_zero
    finally:
        PM._RATE_KEY_RE, PM._zero_month_row = real_re, real_zero
        fails, total = saved
    check("(h) dot bien bo dat None -> bo (a) HONG", b1)
    check("(h) dot bien template.copy() -> bo (a) HONG", b2)


def main():
    mes_gateway.request = H.MES.request
    dw_reader._run = H.KHO.run
    try:
        H.env()
        case_a()
        case_b()
        case_c()
        case_d()
        case_e()
        case_f()
        case_g()
        case_bien()
        case_oee()
        case_mutation()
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
