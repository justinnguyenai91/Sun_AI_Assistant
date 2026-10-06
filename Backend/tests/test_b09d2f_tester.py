# -*- coding: utf-8 -*-
"""B09d2f — tester: ca co tinh lam hong _apply_order_by / _apply_limit / _khop_field / _order_desc cap module
va ghi chu thang dien. Khong Groq / MES / sun_dw.

  (1) limit la: "3", 2.5, Decimal, NaN, inf, "-1", [], {} -> khong nem; chi so nguyen duong moi cat
  (2) gia tri lan kieu: Decimal, "1,200", NaN, chuoi "nan", dong khong phai dict; khong sua list goc
  (3) direction: ma tran (ZWSP, BOM, "Asc ", "aSc", "ascending", "descending", so, list, "   ")
  (4) field khong phan biet hoa/thuong ngoai _PO_DIMS ("OEE_Percent" -> "oee_percent")
  (5) hoi_sau giu nguyen ca khi co order_by + limit; data khong phai list -> rong
  (6) ghi chu thang dien qua ranh nam 2025-11..2026-02: dung 3 thang, dung thu tu, ca vi/en, goi lai khong nhan
      doi, khong co data_notes.begin() khong nem; dong dien khong them khoa; khoang nguoc khong ghi chu
  (7) TOP-N SAI SO (ky vong dung): cot lan "N/A" + limit -> van ra dong lon nhat; cot thang co None -> van sap
  (8) TOP-N SAI SO (ky vong dung): adapter co limit ma khong sap duoc (khong order_by / field khong co)
      -> khong cat, tra du dong (cat N dong dau theo thu tu adapter = bia "top N")
  (9) dot bien tren ban chep trong mkdtemp -> bo do

Chay:  python tests/test_b09d2f_tester.py   (tu thu muc Backend)
"""
import contextlib
import io
import logging
import os
import sys
from decimal import Decimal

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import test_fill_thang_b09d2d_tester as T  # noqa: E402
from app.adapters import data_notes  # noqa: E402
from app.adapters import mes_api_adapter as maa  # noqa: E402
from app.planner import planner as PL  # noqa: E402
from app.planner.planner import Planner  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def ad(P, adapter, rows, ob=None, lim=None):
    p = {"adapter": adapter, "order_by": ob, "limit": lim}
    data = [dict(r) if isinstance(r, dict) else r for r in rows] if isinstance(rows, list) else rows
    return P(None, None, maa.ApiDataAdapter())._response_phase(data, p)


R = [{"line": "L1", "oee": 80}, {"line": "L2", "oee": 95}, {"line": "L3", "oee": 60}]


def lines(out):
    return [r.get("line") for r in out["data"] if isinstance(r, dict)]


# ---------------------------------------------------------------- (1)
def case_limit(P=Planner):
    ob = {"field": "oee", "direction": "desc"}
    ky_vong = {"3": 3, 2.5: 2, Decimal("2"): 2, float("nan"): 3, float("inf"): 3, "-1": 3, "abc": 3,
               0: 3, -2: 3, None: 3, True: 1}
    for lim, n in ky_vong.items():
        try:
            out = ad(P, "oee", R, ob, lim)
            check("(1) limit %r -> %d dong: %s" % (lim, n, lines(out)), out["count"] == n and len(out["data"]) == n
                  and lines(out) == ["L2", "L1", "L3"][:n])
        except Exception as e:  # noqa: BLE001
            check("(1) limit %r nem %r" % (lim, e), False)
    for lim in ([], {}, object()):
        try:
            out = ad(P, "oee", R, ob, lim)
            check("(1) limit %r khong cat" % type(lim).__name__, out["count"] == 3)
        except Exception as e:  # noqa: BLE001
            check("(1) limit %r nem %r" % (type(lim).__name__, e), False)


# ---------------------------------------------------------------- (2)
def case_types(P=Planner):
    out = ad(P, "oee", [{"oee": Decimal("80.5")}, {"oee": 95}, {"oee": "1,200"}], {"field": "oee"})
    check("(2) Decimal + '1,200' giam: %s" % out["data"],
          [r["oee"] for r in out["data"]] == ["1,200", 95, Decimal("80.5")])
    for d in ("asc", "desc"):
        out = ad(P, "oee", [{"oee": float("nan")}, {"oee": 1}, {"oee": None}, {"oee": 2}], {"field": "oee",
                                                                                           "direction": d})
        v = [r["oee"] for r in out["data"]]
        check("(2) NaN/None xuong cuoi (%s): %s" % (d, v), v[:2] == ([1, 2] if d == "asc" else [2, 1]))
        out = ad(P, "oee", [{"oee": "nan"}, {"oee": 1}, {"oee": 2}], {"field": "oee", "direction": d})
        check("(2) chuoi 'nan' xuong cuoi (%s)" % d, out["data"][-1]["oee"] == "nan")
    out = ad(P, "oee", [1, {"oee": 1}, None, {"oee": 3}], {"field": "oee"}, 2)
    check("(2) dong khong phai dict xuong cuoi, limit 2: %s" % out["data"],
          out["data"] == [{"oee": 3}, {"oee": 1}])
    goc = [{"oee": 1}, {"oee": 2}]
    snap = [dict(r) for r in goc]
    PL._apply_order_by(goc, {"field": "oee"})
    check("(2) _apply_order_by khong doi list goc", goc == snap)
    check("(2) rows rong / None / dict giu nguyen",
          PL._apply_order_by([], {"field": "a"}) == [] and PL._apply_order_by(None, {"field": "a"}) is None
          and PL._apply_limit({"x": 1}, 1) == {"x": 1})


# ---------------------------------------------------------------- (3)
def case_direction(P=Planner, od=None):
    od = od or PL._order_desc
    tang = ("Asc ", "aSc", "ascending", "​asc", "ASCENDING﻿", " asc ", "asc\t")
    giam = ("descending", "desc", "", None, "   ", 1, 0, ["asc"], "a", "DESC​")
    for d in tang:
        check("(3) %r -> tang" % d, od({"field": "x", "direction": d}) is False)
    for d in giam:
        check("(3) %r -> giam" % (d,), od({"field": "x", "direction": d}) is True)
    check("(3) thieu direction -> giam", od({"field": "x"}) is True)
    check("(3) ob khong phai dict -> giam", od("asc") is True and od(None) is True)


# ---------------------------------------------------------------- (4)
def case_field(P=Planner):
    rows = [{"line": "L1", "oee_percent": 50}, {"line": "L2", "oee_percent": 90}, {"line": "L3", "oee_percent": 70}]
    for f in ("OEE_Percent", "oee_percent", " Oee_Percent​", "OEE_PERCENT"):
        out = ad(P, "oee", rows, {"field": f, "direction": "desc"}, 2)
        check("(4) field %r -> [L2, L3]: %s" % (f, lines(out)), lines(out) == ["L2", "L3"])
    for f in ("", None, 5, ["oee_percent"]):
        check("(4) _khop_field(%r) -> None" % (f,), PL._khop_field(f, rows) is None)
    check("(4) _khop_field khong co dong dict -> None", PL._khop_field("a", [1, None]) is None)


# ---------------------------------------------------------------- (5)
def case_hoi_sau(P=Planner):
    rows = [{"section": "nghi_pham", "x": 1}, {"section": "lenh", "x": 3}, {"section": "loi", "x": 2}]
    out = ad(P, "hoi_sau", rows, {"field": "x", "direction": "asc"}, 1)
    check("(5) hoi_sau giu nguyen thu tu + so dong: %s" % out, out["data"] == rows and out["count"] == 3)
    for ad_ in ("hoi_sau", "oee", "wh"):
        out = ad(P, ad_, {"data": [1]}, None, 1)
        check("(5) %s data dict -> rong" % ad_, out == {"data": [], "count": 0})


# ---------------------------------------------------------------- (6)
API = [T.C.po(1, "L1", "M1", "2025-11-15", 300, 270, 30)]


def case_note(P=Planner):
    data_notes.begin()
    p = T.plan(["month"], "2025-11-01", "2026-02-28")
    full = T.full(P, p, API)
    miss = ["2025-12", "2026-01", "2026-02"]
    check("(6) ranh nam: thang_khong_du_lieu = %s" % full.get("thang_khong_du_lieu"),
          full.get("thang_khong_du_lieu") == miss)
    check("(6) bang du 4 thang theo thu tu: %s" % T.months(full["data"]),
          T.months(full["data"]) == ["2025-11"] + miss)
    notes = data_notes.snapshot()["notes"]
    check("(6) mot ghi chu, vi + en nhac du 3 thang theo thu tu: %s" % notes,
          len(notes) == 1 and ", ".join(miss) in notes[0][0] and ", ".join(miss) in notes[0][1])
    T.full(P, p, API)
    check("(6) goi lai khong nhan doi ghi chu", len(data_notes.snapshot()["notes"]) == 1)
    en = data_notes.warnings(False, False)
    vi = data_notes.warnings(True, False)
    check("(6) warnings en tieng Anh: %s" % en, any("No data for month(s) 2025-12" in w for w in en)
          and not any("Tháng 2025-12" in w for w in en))
    check("(6) warnings vi tieng Viet", any("Tháng 2025-12" in w for w in vi))
    khuon = set(full["data"][0].keys())
    check("(6) dong dien khong them khoa", all(set(r.keys()) == khuon for r in full["data"]))
    tok = data_notes._state.set(None)
    try:
        out = T.full(P, p, API)
        check("(6) khong begin() -> khong nem, van co khoa meta", out.get("thang_khong_du_lieu") == miss)
    finally:
        data_notes._state.reset(tok)
    data_notes.begin()
    out = T.full(P, T.plan(["month"], "2026-02-01", "2025-11-30"), API)
    check("(6) khoang nguoc -> khong ghi chu, khong khoa",
          "thang_khong_du_lieu" not in out and not data_notes.snapshot()["notes"])
    data_notes.begin()
    out = T.full(P, T.plan(["month"], "2025-11-01", "2026-02-28", limit=3), API)
    check("(6) cau top-N (limit 3) khong dien -> khong ghi chu",
          "thang_khong_du_lieu" not in out and not data_notes.snapshot()["notes"])


# ---------------------------------------------------------------- (7)
def case_mixed_top(P=Planner):
    out = ad(P, "oee", [{"line": "L1", "oee": 80}, {"line": "L2", "oee": "N/A"}, {"line": "L3", "oee": 95},
                        {"line": "L4", "oee": 60}], {"field": "oee", "direction": "desc"}, 1)
    check("(7) cot co 'N/A', top 1 giam -> L3 (95), khong phai dong dau: %s" % lines(out), lines(out) == ["L3"])
    out = ad(P, "oee", [{"month": "2026-02"}, {"month": None}, {"month": "2026-01"}],
             {"field": "month", "direction": "asc"})
    v = [r["month"] for r in out["data"]]
    check("(7) cot thang co None, asc -> 01, 02, None: %s" % v, v == ["2026-01", "2026-02", None])


# ---------------------------------------------------------------- (8)
def case_cut_unsorted(P=Planner):
    out = ad(P, "oee", R, None, 1)
    check("(8) limit khong order_by -> khong cat (khong bia top 1): %s" % lines(out), out["count"] == 3)
    out = ad(P, "oee", R, {"field": "defect_count", "direction": "desc"}, 1)
    check("(8) field khong co trong dong + limit -> khong cat: %s" % lines(out), out["count"] == 3)


# ---------------------------------------------------------------- (9) dot bien
MUTANTS = (
    ("_khop_field bo lower()", "    return thap.get(k.lower())\n", "    return None\n", (case_field,)),
    ("_order_desc strip() thuong", ".strip(_EDGE).lower().startswith(\"asc\")", ".strip().lower().startswith(\"asc\")",
     (case_direction,)),
    ("bo khoa thang_khong_du_lieu", "response[\"thang_khong_du_lieu\"] = list(missing)", "pass", (case_note,)),
    ("limit 0 cat het", "    if n <= 0:\n        return rows\n    return rows[:n]",
     "    if n < 0:\n        return rows\n    return rows[:n]", (case_limit,)),
    ("NaN khong xuong cuoi", "if f is None or math.isnan(f):", "if f is None:", (case_types,)),
)


def case_mutants():
    global fails, total
    with open(T.PLANNER_PY, "rb") as fh:
        src = fh.read().decode("utf-8")
    for i, (ten, old, new, cases) in enumerate(MUTANTS):
        if old not in src:
            check("(9) %s: tim thay doan nguon" % ten, False)
            continue
        P = T.load_from_source(src.replace(old, new, 1).encode("utf-8"), "planner_mut_b09d2f_t_%d" % i)
        mod = sys.modules[P.__module__]
        saved = (fails, total)
        with contextlib.redirect_stdout(io.StringIO()):
            for fn in cases:
                try:
                    if fn is case_direction:
                        fn(P, mod._order_desc)
                    elif fn in (case_field, case_types):
                        # cac ham cap module: tro tam PL sang ban dot bien
                        globals()["PL"] = mod
                        try:
                            fn(P)
                        finally:
                            globals()["PL"] = sys.modules["app.planner.planner"]
                    else:
                        fn(P)
                except Exception:  # noqa: BLE001
                    fails += 1
        bat = fails > saved[0]
        fails, total = saved
        check("(9) dot bien '%s' -> bo do" % ten, bat)


def main():
    logging.disable(logging.WARNING)
    for fn in (case_limit, case_types, case_direction, case_field, case_hoi_sau, case_note, case_mixed_top,
               case_cut_unsorted, case_mutants):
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
