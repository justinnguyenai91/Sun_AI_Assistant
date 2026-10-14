# -*- coding: utf-8 -*-
"""B09d2d tester vong 3 (sau sua 2, 5015ff5) — khong Groq / MES / sun_dw.

  (1) ma tran direction: None, "", desc/DESC, " ASC ", asc, descending, ascending, NBSP, ZWSP, so, bool, list
      -> dong that sau dien giu thu tu _response_phase; thang don dieu dung chieu _order_desc; tong khong doi
  (2) so kho FAC01 (doi chieu psql sun_reader 06/10): 10/11/01 = 45237/43195/192 · 17592/12633/43 · 46649/46259/546,
      12 thieu -> dong 0; ranh nam 12/2024..02/2025 (thieu 01/2025) 32629/28255/1988 · 102112/95487/1022
  (3) khong dien: limit True/"3"/5, order_by cot khac, group_by khong month, data rong, from > to
  (4) limit 0 / -1 / "abc" (_apply_limit khong cat) -> van dien
  (5) "ascending": hien coi la giam o CA HAI buoc (nhat quan) — ghi nhan, khong do (NEN SUA SAU)
  (6) dot bien tren ban chep trong mkdtemp: fill doc "desc" mac dinh tang / _order_desc bo strip -> bo do

Chay:  python tests/test_b09d2d_tester3.py   (tu thu muc Backend)
"""
import contextlib
import io
import os
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import test_fill_thang_b09d2d_tester as T  # noqa: E402
import test_planner_gb_chuoi_b09d2c as C  # noqa: E402
from app.planner import planner as PL  # noqa: E402
from app.planner.planner import Planner  # noqa: E402

fails = 0
total = 0
QTY = ("totalPlanQty", "totalActualQty", "totalDefectQty")


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def is_fill(r):
    return isinstance(r, dict) and all(not r.get(k) for k in QTY)


def sums(rows):
    return tuple(sum(float(r.get(k) or 0) for r in rows if isinstance(r, dict)) for k in QTY)


def mono(ms, desc):
    ms = [m for m in ms if m]
    return ms == sorted(ms, reverse=desc)


DIRS = (None, "", "desc", "DESC", " ASC ", "asc", "descending", "ascending", "\xa0asc\xa0", "\xa0DESC",
        "​asc", 1, 0, -1, 1.5, True, False, ["asc"], "tang dan", "MISSING")


def _ob(d):
    return {"field": "month"} if d == "MISSING" else {"field": "month", "direction": d}


# ---------------------------------------------------------------- (1)
def case_dirs(P=Planner):
    for nguon, rows in (("API", T.API), ("KHO", T.KHO)):
        for gb in (["month"], ["year", "month"], ["year", "month", "line"]):
            for d in DIRS:
                ob = _ob(d)
                p = T.plan(gb, "2025-10-01", "2026-01-31", order_by=ob)
                r0 = T.resp(P, p, rows)
                out = T.full(P, p, rows)["data"]
                that = [r for r in out if not is_fill(r)]
                ten = "(1) %s %r dir=%r" % (nguon, gb, d)
                desc = PL._order_desc(ob)
                check("%s: dong that giu thu tu %s -> %s" % (ten, T.months(r0), T.months(out)),
                      T.months(that) == T.months(r0))
                check("%s: don dieu theo _order_desc=%s: %s" % (ten, desc, T.months(out)), mono(T.months(out), desc))
                check("%s: tong khong doi" % ten, sums(out) == sums(r0))
                check("%s: chi thang 12 duoc dien" % ten,
                      sorted({r.get("month") for r in out if is_fill(r)}) == ["2025-12"])


# ---------------------------------------------------------------- (2) so kho
def _k(d, line, plan, actual, defect):
    return dict(C.krow(d, line, "M1", 1.0, plan, actual), defectQty=float(defect))


KHO_Q4 = [_k("2025-10-01", "L1", 45000, 43000, 100), _k("2025-10-31", "L2", 237, 195, 92),
          _k("2025-11-15", "L1", 17592, 12633, 43),
          _k("2026-01-01", "L1", 46000, 46000, 500), _k("2026-01-31", "L3", 649, 259, 46)]
SO_Q4 = {"2025-10": (45237, 43195, 192), "2025-11": (17592, 12633, 43), "2026-01": (46649, 46259, 546),
         "2025-12": (0, 0, 0)}
KHO_NAM = [_k("2024-12-31", "L1", 32629, 28255, 1988), _k("2025-02-01", "L1", 102112, 95487, 1022)]
SO_NAM = {"2024-12": (32629, 28255, 1988), "2025-01": (0, 0, 0), "2025-02": (102112, 95487, 1022)}


def case_kho(P=Planner):
    for rows, frm, to, so, thieu in ((KHO_Q4, "2025-10-01", "2026-01-31", SO_Q4, "2025-12"),
                                     (KHO_NAM, "2024-12-01", "2025-02-28", SO_NAM, "2025-01")):
        for gb in (["month"], ["year", "month"]):
            for d in ("asc", "desc", "MISSING"):
                p = T.plan(gb, frm, to, order_by=_ob(d))
                out = T.full(P, p, rows)["data"]
                ten = "(2) %s..%s %r %r" % (frm[:7], to[:7], gb, d)
                got = {r.get("month"): tuple(int(float(r.get(k) or 0)) for k in QTY) for r in out}
                check("%s: so tung thang %r" % (ten, got), got == so)
                check("%s: 1 dong moi thang" % ten, len(out) == len(so))
                fill = [r for r in out if r.get("month") == thieu]
                if gb[0] == "year":
                    check("%s: year dong dien = %s, %r" % (ten, thieu[:4], fill),
                          len(fill) == 1 and str(fill[0].get("year")) == thieu[:4])
                    yr = {r.get("month"): str(r.get("year")) for r in out}
                    check("%s: year moi dong khop thang %r" % (ten, yr), all(v == m[:4] for m, v in yr.items()))


# ---------------------------------------------------------------- (3)(4) dien / khong dien
def case_khong_dien(P=Planner):
    base = dict(order_by={"field": "month", "direction": "asc"})
    for ten, kw, gb, rows, frm, to, dien in (
            ("limit True", dict(base, limit=True), ["month"], T.API, "2025-10-01", "2026-01-31", False),
            # B65-1 vong sua (B09d2dv): top-N xep + cat chi tren dong that -> khong chen dong 0 (thang trong chi
            # neu rieng o thang_khong_du_lieu, kiem trong test_b65_1_luot3)
            ("limit '3'", dict(base, limit="3"), ["month"], T.API, "2025-10-01", "2026-01-31", False),
            ("limit 5", dict(base, limit=5), ["month"], T.API, "2025-10-01", "2026-01-31", False),
            ("order_by totalActualQty", dict(order_by={"field": "totalActualQty", "direction": "desc"}), ["month"],
             T.API, "2025-10-01", "2026-01-31", False),
            ("group_by line", base, ["line"], T.API, "2025-10-01", "2026-01-31", False),
            ("data rong", base, ["month"], [], "2025-10-01", "2026-01-31", False),
            ("from > to", base, ["month"], T.API, "2026-01-31", "2025-10-01", False),
            ("limit 0", dict(base, limit=0), ["month"], T.API, "2025-10-01", "2026-01-31", True),
            ("limit -1", dict(base, limit=-1), ["month"], T.API, "2025-10-01", "2026-01-31", True),
            ("limit 'abc'", dict(base, limit="abc"), ["month"], T.API, "2025-10-01", "2026-01-31", True),
            ("limit None", dict(base, limit=None), ["month"], T.API, "2025-10-01", "2026-01-31", True)):
        p = T.plan(gb, frm, to, **kw)
        r0 = T.resp(P, p, rows)
        out = T.full(P, p, rows)["data"]
        n_fill = sum(1 for r in out if is_fill(r)) - sum(1 for r in r0 if is_fill(r))
        if dien:
            check("(4) %s: dien dung 1 thang (%d)" % (ten, n_fill), n_fill == 1)
        else:
            check("(3) %s: khong dien, y het _response_phase" % ten, out == r0)
        check("(3/4) %s: tong khong doi" % ten, sums(out) == sums(r0))
    # B65-1 vong sua: qua _response_phase thi top-N di nhanh _dien_thang_xep_hang (khong chen dong 0) -> chan
    # "limit True" chi con chay khi goi thang _fill (khong co bang truoc cat) -> kiem rieng de dot bien bat duoc
    p = T.plan(["month"], "2025-10-01", "2026-01-31", order_by={"field": "month", "direction": "asc"}, limit=True)
    data = [dict(r) for r in T.resp(P, T.plan(["month"], "2025-10-01", "2026-01-31"), T.API)]
    out = P(None, None, T.maa.ApiDataAdapter())._fill_missing_periods({"data": [dict(r) for r in data],
                                                                        "count": len(data)}, p)["data"]
    check("(3) limit True goi thang: khong dien %r" % T.months(out), out == data)


# ---------------------------------------------------------------- (5) ascending
def case_ascending(P=Planner):
    p = T.plan(["month"], "2025-10-01", "2026-01-31", order_by={"field": "month", "direction": "ascending"})
    out = T.months(T.full(P, p, T.API)["data"])
    r0 = T.months(T.resp(P, p, T.API))
    check("(5) ascending: hai buoc cung chieu (that %s, sau dien %s)" % (r0, out),
          [m for m in out if m != "2025-12"] == r0)
    if out != sorted(out):
        print("  [ghi nhan] 'ascending' ra giam %s — NEN SUA SAU (resolver chi sinh asc/desc)" % out)


# ---------------------------------------------------------------- (6) dot bien
MUTANTS = (
    ("fill doc direction rieng, mac dinh tang",
     "                _desc = _order_desc(_ob)\n",
     "                _desc = str(_ob.get(\"direction\") or \"\").strip().lower() == \"desc\"\n", (case_dirs,)),
    ("_order_desc bo strip",
     "return not str(ob.get(\"direction\") or \"desc\").strip(_EDGE).lower().startswith(\"asc\")",
     "return not str(ob.get(\"direction\") or \"desc\").lower().startswith(\"asc\")", (case_dirs,)),
    ("dong dien chep so cua khuon",
     "rows.append(_zero_month_row(template, month))",
     "rows.append(dict(template, month=month))", (case_kho,)),
    ("bo chan limit True",
     "            if _lim is True:\n                return response\n",
     "            if False:\n                return response\n", (case_khong_dien,)),
)


def case_mutants():
    global fails, total
    with open(T.PLANNER_PY, "rb") as fh:
        src = fh.read().decode("utf-8")
    for i, (ten, old, new, cases) in enumerate(MUTANTS):
        if old not in src:
            check("(6) %s: tim thay doan nguon" % ten, False)
            continue
        P = T.load_from_source(src.replace(old, new).encode("utf-8"), "planner_mut_b09d2d_t3_%d" % i)
        saved = (fails, total)
        with contextlib.redirect_stdout(io.StringIO()):
            for fn in cases:
                try:
                    fn(P)
                except Exception:  # noqa: BLE001
                    fails += 1
        bat = fails > saved[0]
        fails, total = saved
        check("(6) dot bien '%s' -> bo do" % ten, bat)


def main():
    for fn in (case_dirs, case_kho, case_khong_dien, case_ascending, case_mutants):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            check("%s: loi %r" % (fn.__name__, e), False)
    print("B09d2d tester3: %d/%d ca dung" % (total - fails, total))
    if fails:
        print("HONG — %d loi" % fails)
        sys.exit(1)
    print("DAT — 0 loi")


if __name__ == "__main__":
    main()
