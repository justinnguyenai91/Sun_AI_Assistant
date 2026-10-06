# -*- coding: utf-8 -*-
"""B09d2d coder vong sua 1 — 4 loi tester vong 1 trong _fill_missing_periods / _zero_month_row:

  (1) cot chieu kieu so (year tu extract_year la int) o dong dien khong duoc thanh 0: year suy tu thang,
      quarter/week/lineCode... -> None; cot dem ten giong chieu (lineCount) van 0
  (2) order_by month desc: sau khi dien van giam dan, dong month None van nam cuoi
  (3) co dong dict ma khong dong nao mang month (dong loi /process-defect de ngay o defectDate) -> khong dien
  (4) (gop B09d2e) rows rong / khong co dong dict / data None -> khong dien thang toan 0
  (5) limit=True -> coi la top-N, khong dien
  (6) thang co du lieu that giu nguyen het gia tri, thang thieu van duoc dien nhu cu
  Moi loi co mot dot bien nguon (nap planner da sua vao mkdtemp) -> bo kiem phai do.

Khong goi Groq / MES / sun_dw. Chay:  python tests/test_fill_thang_b09d2d_sua1.py  (tu Backend)
"""
import contextlib
import copy
import importlib.util
import io
import os
import shutil
import sys
import tempfile

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)

from app.planner import planner as PM  # noqa: E402

PLANNER_PY = os.path.join(BACKEND, "app", "planner", "planner.py")
PO = "/productionOrder/search"
PD = "/process-defect"

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def plan(gb, endpoint=PO, frm="2025-10-01", to="2026-01-31", **kw):
    p = {"endpoint": endpoint, "group_by": gb, "from": frm, "to": to, "filters": {"factoryCode": "FAC01"}}
    p.update(kw)
    return p


def fill(P, rows, p):
    x = P(None, None, None)
    return x._fill_missing_periods({"data": copy.deepcopy(rows) if isinstance(rows, list) else rows,
                                    "count": len(rows) if isinstance(rows, list) else 0}, p)


def months(out):
    return [r.get("month") if isinstance(r, dict) else "KHONG_DICT" for r in out["data"]]


def row(m, **kw):
    r = {"month": m, "factoryCode": "FAC01", "totalPlanQty": 100, "totalActualQty": 90, "totalDefectQty": 3,
         "plan_attainment_percent": 90.0}
    r.update(kw)
    return r


# ---------------------------------------------------------------- (1) cot chieu kieu so
def case_dim(P):
    for gb in (["year", "month"], ["month", "year"]):
        rows = [row("2025-10", year=2025, quarter=4, week=40, lineCount=5, lineCode="L1", modelCode="M1"),
                row("2025-11", year=2025, quarter=4, week=44, lineCount=4, lineCode="L1", modelCode="M1"),
                row("2026-01", year=2026, quarter=1, week=1, lineCount=4, lineCode="L1", modelCode="M1")]
        out = fill(P, rows, plan(gb))
        z = [r for r in out["data"] if r.get("month") == "2025-12"]
        check("(1) %r: 1 dong dien 12 (%d)" % (gb, len(z)), len(z) == 1)
        z = z[0] if z else {}
        check("(1) %r: year = 2025 (%r)" % (gb, z.get("year")), z.get("year") == 2025)
        check("(1) %r: quarter/week/lineCode/modelCode -> None %r" % (gb, z),
              all(k in z and z[k] is None for k in ("quarter", "week", "lineCode", "modelCode")))
        check("(1) %r: lineCount (cot dem) -> 0 (%r)" % (gb, z.get("lineCount")), z.get("lineCount") == 0)
        check("(1) %r: so luong -> 0" % (gb,), z.get("totalPlanQty") == 0 and z.get("totalActualQty") == 0)
    # year dang chuoi giu dang chuoi; vat nam: thang dien 2026-01 phai la 2026 chu khong chep nam cua khuon
    rows = [row("2025-11", year="2025"), row("2025-12", year="2025")]
    out = fill(P, rows, plan(["year", "month"], frm="2025-11-01", to="2026-02-28"))
    ys = {r["month"]: r.get("year") for r in out["data"]}
    check("(1) year chuoi + vat nam %r" % ys, ys.get("2026-01") == "2026" and ys.get("2026-02") == "2026")
    # Hoa/thuong: "Year", "YEAR" cung la chieu
    rows = [row("2025-10", Year=2025), row("2025-11", Year=2025)]
    out = fill(P, rows, plan(["year", "month"], frm="2025-10-01", to="2025-12-31"))
    z = [r for r in out["data"] if r.get("month") == "2025-12"]
    check("(1) khoa 'Year' -> 2025 %r" % z, bool(z) and z[0].get("Year") == 2025)


# ---------------------------------------------------------------- (2) order_by desc
def case_desc(P):
    base = [row("2026-01"), row("2025-11"), row("2025-10"), row(None, totalPlanQty=7)]
    for ob in ({"field": "month", "direction": "desc"}, {"field": "Month", "direction": "DESC"},
               {"field": "month", "direction": " desc "},
               # sua 2: thieu direction / None / "" / "descending" -> _apply_order_by da sap giam, fill phai giu giam
               {"field": "month"}, {"field": "month", "direction": None}, {"field": "month", "direction": ""},
               {"field": "month", "direction": "descending"}):
        ms = months(fill(P, base, plan("month", order_by=ob)))
        check("(2) %r: giam dan, None cuoi %r" % (ob, ms), ms == ["2026-01", "2025-12", "2025-11", "2025-10", None])
    for ob in ({"field": "month", "direction": "asc"}, {"field": "month", "direction": " ASC "}, None):
        ms = months(fill(P, base, plan("month", order_by=ob)))
        check("(2) %r: tang dan, None cuoi %r" % (ob, ms), ms == ["2025-10", "2025-11", "2025-12", "2026-01", None])
    # nhieu line trong 1 thang: desc khong dao thu tu line trong cung thang (sort on dinh)
    rows = [row("2026-01", lineCode="L1"), row("2026-01", lineCode="L2"), row("2025-10", lineCode="L1"),
            row("2025-10", lineCode="L2")]
    out = fill(P, rows, plan(["month", "line"], order_by={"field": "month", "direction": "desc"}))
    seq = [(r.get("month"), r.get("lineCode")) for r in out["data"]]
    check("(2) desc nhieu line giu thu tu line %r" % seq,
          seq == [("2026-01", "L1"), ("2026-01", "L2"), ("2025-12", None), ("2025-11", None),
                  ("2025-10", "L1"), ("2025-10", "L2")])


# ---------------------------------------------------------------- (3) dong khong mang khoa month
def case_nomonth(P):
    rows = [{"line": "L1", "model": "M1", "symptom": "Xuoc", "defectQty": 5, "inputQty": 100,
             "defectDate": "2025-11-12"},
            {"line": "L2", "model": "M2", "symptom": "Nut", "defectQty": 2, "inputQty": 50,
             "defectDate": "2025-12-03"}]
    for gb, ep in (("month", PD), (["month"], PD), (["month", "line"], PD), (["month", "line"], PO)):
        out = fill(P, rows, plan(gb, endpoint=ep))
        check("(3) %s %r: khong dien, giu nguyen dong that %r" % (ep, gb, out["data"]), out["data"] == rows)
    # month None / "" o moi dong cung vay
    rows2 = [row(None), row("")]
    out = fill(P, rows2, plan("month"))
    check("(3) month None/'' o moi dong: khong dien %r" % months(out), months(out) == [None, ""])


# ---------------------------------------------------------------- (4) du lieu rong (B09d2e)
def case_empty(P):
    for rows in ([], [None, "x", 3], None, "abc"):
        out = fill(P, rows, plan("month"))
        d = out.get("data")
        has_zero = isinstance(d, list) and any(isinstance(r, dict) and r.get("totalPlanQty") == 0 for r in d)
        check("(4) data %r: khong dien thang toan 0 (%r)" % (rows, d), not has_zero)
        check("(4) data %r: khong co dong dict bia" % (rows,),
              not (isinstance(d, list) and any(isinstance(r, dict) for r in d)))


# ---------------------------------------------------------------- (5) limit True
def case_limit(P):
    rows = [row("2025-10"), row("2025-11")]
    out = fill(P, rows, plan("month", limit=True))
    check("(5) limit=True: khong dien %r" % months(out), months(out) == ["2025-10", "2025-11"])
    out = fill(P, rows, plan("month", limit=False))
    check("(5) limit=False: van dien %r" % months(out), months(out) == ["2025-10", "2025-11", "2025-12", "2026-01"])


# ---------------------------------------------------------------- (6) thang co du lieu giu nguyen
def case_real(P):
    rows = [row("2025-10", totalPlanQty=45237, totalActualQty=43195, totalDefectQty=192,
                plan_attainment_percent=95.49),
            row("2025-11", totalPlanQty=17592, totalActualQty=12633, totalDefectQty=43, plan_attainment_percent=71.81),
            row("2026-01", totalPlanQty=46649, totalActualQty=46259, totalDefectQty=546,
                plan_attainment_percent=99.16)]
    out = fill(P, rows, plan("month"))
    by = {r["month"]: r for r in out["data"]}
    check("(6) 4 thang %r" % months(out), months(out) == ["2025-10", "2025-11", "2025-12", "2026-01"])
    check("(6) thang that giu nguyen", all(by.get(r["month"]) == r for r in rows))
    z = by.get("2025-12", {})
    check("(6) thang 12 dien 0/None %r" % z, z.get("totalPlanQty") == 0 and z.get("plan_attainment_percent") is None
          and z.get("factoryCode") == "FAC01")
    check("(6) count = 4", out.get("count") == 4)


CASES = (case_dim, case_desc, case_nomonth, case_empty, case_limit, case_real)

MUTANTS = (
    ("(1) bo nhanh cot chieu", "        elif _is_dim_key(k):\n", "        elif False:\n", case_dim),
    ("(2) bo reverse desc", "rows.sort(key=_mval, reverse=_desc)", "rows.sort(key=_mval)", case_desc),
    ("(3)(4) bo chan khi khong co thang that", "            if not existing_months:\n                return response\n",
     "            if False:\n                return response\n", case_nomonth),
    # (4) quay lai hanh vi cu: bo chan + khuon toi thieu khi khong co dong dict
    ("(4) bo chan + khuon toi thieu cu", [
        ("            if not existing_months:\n                return response\n",
         "            if False:\n                return response\n"),
        ("template = next(r for r in rows if isinstance(r, dict))",
         "template = next((r for r in rows if isinstance(r, dict)), {\"month\": \"\", \"totalPlanQty\": 0})")],
     None, case_empty),
    ("(5) bo chan limit=True", "            if _lim is True:\n", "            if False:\n", case_limit),
)


def load_from_source(src: bytes, name: str):
    """Nap planner tu chuoi nguon vao file trong mkdtemp rieng; chi xoa dung thu muc do."""
    tmp = tempfile.mkdtemp(prefix="b09d2d_sua1_")
    try:
        path = os.path.join(tmp, name + ".py")
        with open(path, "wb") as fh:
            fh.write(src)
        spec = importlib.util.spec_from_file_location("app.planner." + name, path)
        mod = importlib.util.module_from_spec(spec)
        mod.__package__ = "app.planner"
        sys.modules["app.planner." + name] = mod
        spec.loader.exec_module(mod)
        return mod.Planner
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def case_mutants():
    global fails, total
    with open(PLANNER_PY, "rb") as fh:
        src = fh.read().decode("utf-8")
    for i, (ten, old, new, fn) in enumerate(MUTANTS):
        pairs = old if isinstance(old, list) else [(old, new)]
        msrc = src
        ok = True
        for o, n in pairs:
            if msrc.count(o) != 1:
                check("(dot bien) %s: doan nguon xuat hien dung 1 lan (%d)" % (ten, msrc.count(o)), False)
                ok = False
                break
            msrc = msrc.replace(o, n)
        if not ok:
            continue
        P = load_from_source(msrc.encode("utf-8"), "planner_mut_sua1_%d" % i)
        saved = (fails, total)
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                fn(P)
            except Exception:  # noqa: BLE001
                fails += 1
        bat = fails > saved[0]
        fails, total = saved
        check("(dot bien) %s -> bo kiem do" % ten, bat)


def main():
    for fn in CASES:
        try:
            fn(PM.Planner)
        except Exception as e:  # noqa: BLE001
            check("%s vo %r" % (fn.__name__, e), False)
    case_mutants()
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
