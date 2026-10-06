# -*- coding: utf-8 -*-
"""B09d2d sua vong 2 — mot ham doc chieu order_by (_order_desc) dung chung cho _apply_order_by (2 cho) va
buoc dien thang thieu (khong Groq / MES / sun_dw).

  (1) _order_desc: thieu / None / "" / "desc" / "descending" -> giam; "asc" (khoang trang, hoa/thuong) -> tang
  (2) pipeline _response_phase -> _fill_missing_periods: dong that sau dien giu dung thu tu buoc truoc,
      chieu dung nhu nguoi hoi (" asc " la tang), API + kho
  (3) order_by cot khac month voi " ASC ": _apply_order_by sap tang (truoc day coi la giam)
  (4) dang {"column": "month"} (buoc truoc khong sap): giu nhu cu — chi giam khi ghi ro desc
  (5) nguon: khong con cho nao tu doc direction ngoai _order_desc (tru nhanh "column")
  (6) dot bien: fill doc direction rieng / _apply_order_by doc rieng / bo strip -> bo kiem do

Chay:  python tests/test_fill_thang_b09d2d_sua2.py   (tu thu muc Backend)
"""
import contextlib
import io
import os
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import test_fill_thang_b09d2d_tester as T  # noqa: E402  (bo gia + du lieu; main() khong chay)
from app.planner import planner as PL  # noqa: E402
from app.planner.planner import Planner  # noqa: E402

fails = 0
total = 0

TANG = ["2025-10", "2025-11", "2025-12", "2026-01"]
GIAM = list(reversed(TANG))


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def is_fill(r):
    return isinstance(r, dict) and all(not r.get(k) for k in ("totalPlanQty", "totalActualQty", "totalDefectQty"))


# ---------------------------------------------------------------- (1) _order_desc
def case_unit(P=Planner):
    giam = ({}, {"field": "month"}, {"direction": None}, {"direction": ""}, {"direction": "desc"},
            {"direction": "DESC"}, {"direction": " desc "}, {"direction": "descending"}, None, "month")
    tang = ({"direction": "asc"}, {"direction": "ASC"}, {"direction": " asc "}, {"direction": "Asc\t"},
            {"direction": "\n asc"}, {"direction": "\xa0asc\xa0"})
    for ob in giam:
        check("(1) %r -> giam" % (ob,), PL._order_desc(ob) is True)
    for ob in tang:
        check("(1) %r -> tang" % (ob,), PL._order_desc(ob) is False)


# ---------------------------------------------------------------- (2) pipeline
DIRS_GIAM = (None, "", "desc", "DESC", " desc ", "descending", "MISSING")
DIRS_TANG = ("asc", "ASC", " asc ", " ASC ", "Asc\t")


def _ob(d):
    return {"field": "month"} if d == "MISSING" else {"field": "month", "direction": d}


def case_pipeline(P=Planner):
    for nguon, rows in (("API", T.API), ("KHO", T.KHO)):
        for gb in (["month"], ["year", "month"]):
            for dirs, ky_vong in ((DIRS_GIAM, GIAM), (DIRS_TANG, TANG)):
                for d in dirs:
                    p = T.plan(gb, "2025-10-01", "2026-01-31", order_by=_ob(d))
                    r0 = T.resp(P, p, rows)
                    out = T.full(P, p, rows)["data"]
                    that = [r for r in out if not is_fill(r)]
                    ten = "(2) %s %r dir=%r" % (nguon, gb, d)
                    check("%s: thu tu dong that giu nhu _response_phase %s -> %s"
                          % (ten, T.months(r0), T.months(out)), T.months(that) == T.months(r0))
                    check("%s: thu tu sau dien %s" % (ten, T.months(out)), T.months(out) == ky_vong)


# ---------------------------------------------------------------- (3) cot khac month
def case_other(P=Planner):
    for nguon, rows in (("API", T.API), ("KHO", T.KHO)):
        for d, rev in ((" ASC ", False), ("asc", False), (None, True), ("descending", True)):
            p = T.plan(["month"], "2025-10-01", "2026-01-31", order_by={"field": "totalActualQty", "direction": d})
            v = [float(r.get("totalActualQty") or 0) for r in T.resp(P, p, rows)]
            check("(3) %s totalActualQty dir=%r: %s" % (nguon, d, v), v == sorted(v, reverse=rev) and len(v) == 3)


# ---------------------------------------------------------------- (4) dang column
def case_column(P=Planner):
    for ob, ky_vong in (({"column": "month"}, TANG), ({"column": "month", "direction": "desc"}, GIAM),
                        ({"column": "month", "direction": " ASC "}, TANG)):
        p = T.plan(["month"], "2025-10-01", "2026-01-31", order_by=ob)
        out = T.full(P, p, T.API)["data"]
        check("(4) %r: %s" % (ob, T.months(out)), T.months(out) == ky_vong)


# ---------------------------------------------------------------- (5) nguon
def case_source():
    with open(T.PLANNER_PY, encoding="utf-8") as fh:
        src = fh.read()
    # B09d2f: hai ban long gop thanh mot ham cap module -> con dung 1 cho
    check("(5) _apply_order_by dung _order_desc", src.count("reverse = _order_desc(ob)") == 1)
    check("(5) fill dung _order_desc", "_desc = _order_desc(_ob)" in src)
    # 1 trong _order_desc + 1 nhanh "column" cua fill
    check("(5) so cho doc direction = 2 (%d)" % src.count('.get("direction")'), src.count('.get("direction")') == 2)


# ---------------------------------------------------------------- (6) dot bien
MUTANTS = (
    ("fill doc direction rieng (mac dinh tang)",
     "_desc = _order_desc(_ob)",
     '_desc = isinstance(_ob, dict) and str(_ob.get("direction") or "").strip().lower() == "desc"',
     (case_pipeline,)),
    ("_apply_order_by (_response_phase) doc rieng, khong strip",
     "\n    reverse = _order_desc(ob)\n",
     '\n    reverse = str(ob.get("direction") or "desc").lower() != "asc"\n',
     (case_pipeline, case_other)),
    ("_order_desc bo strip",
     'str(ob.get("direction") or "desc").strip(_EDGE).lower().startswith("asc")',
     'str(ob.get("direction") or "desc").lower().startswith("asc")',
     (case_unit, case_pipeline)),
    ("_order_desc mac dinh tang",
     'str(ob.get("direction") or "desc").strip(_EDGE).lower().startswith("asc")',
     'str(ob.get("direction") or "asc").strip(_EDGE).lower().startswith("asc")',
     (case_pipeline,)),
)


def case_mutants():
    global fails, total
    with open(T.PLANNER_PY, "rb") as fh:
        src = fh.read().decode("utf-8")
    for i, (ten, old, new, cases) in enumerate(MUTANTS):
        if src.count(old) != 1:
            check("(dot bien) %s: doan nguon xuat hien dung 1 lan (%d)" % (ten, src.count(old)), False)
            continue
        try:
            P = T.load_from_source(src.replace(old, new).encode("utf-8"), "planner_mut_b09d2d_s2_%d" % i)
        except Exception as e:  # noqa: BLE001
            check("(dot bien) %s: nap duoc %r" % (ten, e), False)
            continue
        # case_unit goi PL._order_desc cua module that -> thay tam bang ham cua ban dot bien
        goc = PL._order_desc
        PL._order_desc = sys.modules[P.__module__]._order_desc
        saved = (fails, total)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                for fn in cases:
                    try:
                        fn(P)
                    except Exception:  # noqa: BLE001
                        fails += 1
        finally:
            PL._order_desc = goc
        bat = fails > saved[0]
        fails, total = saved
        check("(dot bien) %s -> bo kiem do" % ten, bat)


def main():
    for fn in (case_unit, case_pipeline, case_other, case_column):
        try:
            fn(Planner)
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            check("%s vo %r" % (fn.__name__, e), False)
    for fn in (case_source, case_mutants):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            check("%s vo %r" % (fn.__name__, e), False)
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
