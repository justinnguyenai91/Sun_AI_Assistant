# -*- coding: utf-8 -*-
"""B09d2g — luat 5 (sap roi moi cat) cho 3 nhanh con lai cua Planner._response_phase:
computed, gom nhom "line", gom nhom nhieu chieu (list). Khong Groq / MES / sun_dw.

Lop dau vao, moi lop chay cho ca 3 nhanh (C = computed, L = group_by "line", G = group_by ["line","model"]):
  (a) gia tri: toan so; so lan "N/A" + None; None/""/NaN; Decimal/"1,200"/"95.5"; ca cot None; hoa (bang nhau)
      x chieu asc/desc x limit 1/3 -> sap dung, cat dung; ca cot None -> du dong, thu tu goc
  (b) limit: 1, 3, 10 (> so dong), 0, -1, None, "2", "abc", True
  (c) field: dung, "V", NBSP/ZWSP o bien, khong co trong dong, thieu order_by, order_by khong phai dict
  (d) direction: "asc", "ASCENDING", " Asc" + NBSP, thieu (mac dinh giam)
  (e) dong rong: [] -> {"data": [], "count": 0}, khong nem
  (f) so that tu data gia (khong va enrich): "line dat ke hoach thap nhat" asc limit 1 -> dung line tu tinh;
      defect_percent desc; avgTactTime co None (dong kho) xuong cuoi; ca cot avgTactTime None -> du dong;
      field khong co cot (xyz_metric; B09d2h da ghep defect_count -> totalDefectQty) -> du dong + log "limit ... bo qua"
  (g) grep/AST: _response_phase khong con goi _apply_limit( / _apply_order_by( truc tiep
  (h) dot bien: _sap_roi_cat cat khong can sap (ban cu) / enrich sau khi sap -> bo do

Gia tri cot sap duoc tiem bang cach thay metrics_computer.enrich_rows (nhanh L/G) va _safe_eval_formula
(nhanh C) -> cung kiem luon enrich chay TRUOC buoc sap (enrich sau thi cot "v" chua co -> khong cat).

Chay:  python tests/test_b09d2g.py   (tu thu muc Backend)
"""
import ast
import logging
import os
import sys
from decimal import Decimal

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)

from app.adapters import mes_api_adapter as maa  # noqa: E402
from app.planner import metrics_insights as MI  # noqa: E402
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


LINES = ["L1", "L2", "L3", "L4", "L5"]
GOC = list(LINES)
NAN = float("nan")
BRANCHES = ("C", "L", "G")


def _pl():
    return Planner(None, None, maa.ApiDataAdapter())


def _line_of(r):
    return r.get("lineCode") or r.get("line")


class _Tiem:
    """Tiem cot "v" = vals[i] cho dong line Li. L/G: qua enrich_rows (chi them khi thieu, nhu ban that).
    C: qua _safe_eval_formula, plan_qty cua Li = i+1 de biet dong nao."""

    def __init__(self, vals):
        self.vals = vals

    def __enter__(self):
        self._enrich = MI.metrics_computer.enrich_rows
        self._eval = PL._safe_eval_formula
        vals = self.vals

        def enrich(rows, locale="vi"):
            for r in rows or []:
                if isinstance(r, dict) and "v" not in r:
                    ln = _line_of(r)
                    if ln in LINES:
                        r["v"] = vals[LINES.index(ln)]
            return rows

        def ev(formula, variables):
            return vals[int(variables["plan_qty"]) - 1]

        MI.metrics_computer.enrich_rows = enrich
        PL._safe_eval_formula = ev
        return self

    def __exit__(self, *a):
        MI.metrics_computer.enrich_rows = self._enrich
        PL._safe_eval_formula = self._eval
        return False


def _api_rows(lines=LINES):
    return [{"id": i, "lineCode": ln, "modelCode": "M1", "planQty": 100.0, "actualQty": 50.0 + i,
             "defectQty": 1.0, "tactTime": 10.0} for i, ln in enumerate(lines)]


def run(br, ob=None, limit=None, rows=None):
    """Chay nhanh br, tra (danh sach line theo thu tu ra, out)."""
    ep = {}
    if ob is not None:
        ep["order_by"] = ob
    if limit is not None:
        ep["limit"] = limit
    if br == "C":
        src = rows if rows is not None else [{"lineCode": ln, "planQty": i + 1} for i, ln in enumerate(LINES)]

        def st(f):
            return {"plan": {"measure": {"op": "sum", "field": f}, "dimension_fields": {"line": ["lineCode"]}},
                    "rows": [dict(r) for r in src]}
        data = {"plan_qty": st("planQty")} if src else {}
        ep.update({"type": "computed", "group_by": "line",
                   "formula": {"metric": "v", "formula": "plan_qty", "variables": {"plan_qty": "plan_qty"}}})
    else:
        src = rows if rows is not None else _api_rows()
        data = [dict(r) for r in src]
        ep["group_by"] = "line" if br == "L" else ["line", "model"]
    out = _pl()._response_phase(data, ep)
    return [_line_of(r) for r in out.get("data") or []], out


def chay(br, vals, ob, limit):
    with _Tiem(vals):
        return run(br, ob, limit)[0]


# ---------------------------------------------------------------- (a) gia tri
# (vals, thu tu giam, thu tu tang); so -> chuoi -> thieu, on dinh khi bang nhau
VECTORS = {
    "toan so": ([30, 10, 50, 20, 40], ["L3", "L5", "L1", "L4", "L2"], ["L2", "L4", "L1", "L5", "L3"]),
    "so + N/A + None": ([30, "N/A", 50, 10, None], ["L3", "L1", "L4", "L2", "L5"], ["L4", "L1", "L3", "L2", "L5"]),
    "None/''/NaN": ([None, "", NAN, 20, 10], ["L4", "L5", "L1", "L2", "L3"], ["L5", "L4", "L1", "L2", "L3"]),
    "Decimal/'1,200'": ([Decimal("1.5"), "1,200", "95.5", 7, Decimal("0")],
                        ["L2", "L3", "L4", "L1", "L5"], ["L5", "L1", "L4", "L3", "L2"]),
    "hoa": ([5, 5, 9, 5, 1], ["L3", "L1", "L2", "L4", "L5"], ["L5", "L1", "L2", "L4", "L3"]),
}


def case_values():
    for br in BRANCHES:
        for ten, (vals, giam, tang) in VECTORS.items():
            for d, exp in (("desc", giam), ("asc", tang)):
                for lim in (1, 3):
                    got = chay(br, vals, {"field": "v", "direction": d}, lim)
                    check("(a) %s %s %s limit %s: %s" % (br, ten, d, lim, got), got == exp[:lim])
        # ca cot None: khong co gi de sap -> du dong, thu tu goc, khong cat
        for lim in (1, 3, True):
            got = chay(br, [None] * 5, {"field": "v", "direction": "asc"}, lim)
            check("(a) %s ca cot None limit %r -> du 5 dong goc: %s" % (br, lim, got), got == GOC)
        got = chay(br, [None, "", NAN, None, ""], {"field": "v"}, 2)
        check("(a) %s ca cot None/''/NaN -> du 5 dong goc: %s" % (br, got), got == GOC)


# ---------------------------------------------------------------- (b) limit
def case_limit():
    vals, giam, _ = VECTORS["toan so"]
    for br in BRANCHES:
        for lim, n in ((1, 1), (3, 3), (10, 5), (0, 5), (-1, 5), (None, 5), ("2", 2), ("abc", 5), (True, 1)):
            got = chay(br, vals, {"field": "v", "direction": "desc"}, lim)
            check("(b) %s limit %r -> %d dong da sap: %s" % (br, lim, n, got), got == giam[:n])
        # khong sap duoc thi limit nao cung khong cat
        for lim in (1, "2", True, 10):
            got = chay(br, vals, {"field": "khong_co"}, lim)
            check("(b) %s field la + limit %r -> du dong goc: %s" % (br, lim, got), got == GOC)


# ---------------------------------------------------------------- (c) field
def case_field():
    vals, giam, _ = VECTORS["toan so"]
    for br in BRANCHES:
        for f in ("v", "V", " v", "v​", " V "):
            got = chay(br, vals, {"field": f, "direction": "desc"}, 2)
            check("(c) %s field %r khop 'v': %s" % (br, f, got), got == giam[:2])
        for ob in ({"field": "khong_co", "direction": "desc"}, {"direction": "asc"}, {"field": None},
                   {"field": ""}, None, "v", ["v"], 5):
            got = chay(br, vals, ob, 2)
            check("(c) %s order_by %r -> du dong goc: %s" % (br, ob, got), got == GOC)


# ---------------------------------------------------------------- (d) direction
def case_direction():
    vals, giam, tang = VECTORS["toan so"]
    for br in BRANCHES:
        for d, exp in (("asc", tang), ("ASCENDING", tang), (" Asc ", tang), ("desc", giam),
                       ("DESCENDING", giam), (None, giam), ("", giam)):
            got = chay(br, vals, {"field": "v", "direction": d}, 2)
            check("(d) %s direction %r: %s" % (br, d, got), got == exp[:2])
        got = chay(br, vals, {"field": "v"}, 2)
        check("(d) %s thieu direction -> giam: %s" % (br, got), got == giam[:2])


# ---------------------------------------------------------------- (e) rong
def case_empty():
    for br in BRANCHES:
        for lim in (1, None):
            try:
                got, out = run(br, {"field": "v", "direction": "asc"}, lim, rows=[])
                check("(e) %s rows rong limit %r -> []: %s" % (br, lim, out), got == [] and out.get("count") == 0)
            except Exception as e:  # noqa: BLE001
                check("(e) %s rows rong nem %r" % (br, e), False)


# ---------------------------------------------------------------- (f) so that, khong tiem
DATA_THAT = [  # line, plan, actual, defect
    ("L1", 100.0, 90.0, 3.0), ("L2", 200.0, 80.0, 8.0), ("L3", 50.0, 49.0, 0.0), ("L4", 120.0, 60.0, 9.0),
]


def _rows_that():
    return [{"id": i, "lineCode": ln, "modelCode": "M1", "planQty": p, "actualQty": a, "defectQty": d,
             "tactTime": 10.0 + i} for i, (ln, p, a, d) in enumerate(DATA_THAT)]


class _Bat(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.msgs = []

    def emit(self, rec):
        self.msgs.append(rec.getMessage())


def case_that():
    # tu tinh tu data gia, khong doc lai ket qua cua ham dang kiem
    dat = {ln: a / p * 100 for ln, p, a, _ in DATA_THAT}
    loi = {ln: d / a * 100 for ln, _, a, d in DATA_THAT}
    thap = min(dat, key=dat.get)
    cao_loi = sorted(loi, key=loi.get, reverse=True)
    for br in ("L", "G"):
        got, out = run(br, {"field": "plan_attainment_percent", "direction": "asc"}, 1, rows=_rows_that())
        check("(f) %s dat ke hoach thap nhat -> %s: %s" % (br, thap, got), got == [thap])
        r = (out.get("data") or [{}])[0]
        check("(f) %s ty le cua %s = %.2f: %r" % (br, thap, dat[thap], r.get("plan_attainment_percent")),
              abs(float(r.get("plan_attainment_percent") or -1) - round(dat[thap], 2)) < 1e-9)
        got, _ = run(br, {"field": "defect_percent", "direction": "desc"}, 2, rows=_rows_that())
        check("(f) %s defect_percent desc top 2 -> %s: %s" % (br, cao_loi[:2], got), got == cao_loi[:2])
        got, _ = run(br, {"field": "yield_percent", "direction": "ascending"}, 1, rows=_rows_that())
        check("(f) %s yield thap nhat -> %s: %s" % (br, cao_loi[0], got), got == [cao_loi[0]])
        # dong kho (poCount, khong tactTime) -> avgTactTime None, phai xuong cuoi ca khi tang
        kho = {"planDate": "2026-08-03", "lineCode": "L9", "modelCode": "M1", "planQty": 10.0,
               "actualQty": 5.0, "defectQty": 0.0, "poCount": 1}
        got, out = run(br, {"field": "avgTactTime", "direction": "asc"}, None, rows=[kho] + _rows_that())
        tact = [r.get("avgTactTime") for r in out["data"]]
        check("(f) %s avgTactTime None (kho) xuong cuoi khi tang: %s %s" % (br, got, tact),
              got[-1] == "L9" and tact[-1] is None and got[:-1] == ["L1", "L2", "L3", "L4"])
        got, _ = run(br, {"field": "avgTactTime", "direction": "asc"}, 1, rows=[kho] + _rows_that())
        check("(f) %s avgTactTime asc limit 1 -> L1 (khong phai L9 None): %s" % (br, got), got == ["L1"])
        k2 = dict(kho, lineCode="L8")
        got, _ = run(br, {"field": "avgTactTime", "direction": "asc"}, 1, rows=[kho, k2])
        check("(f) %s ca cot avgTactTime None -> du 2 dong: %s" % (br, got), sorted(got) == ["L8", "L9"])
        # field khong co cot / khong co alias -> du dong + log bo qua.
        # B09d2h: truoc day ca nay dung "defect_count" (chua ghep duoc totalDefectQty); B09d2h ghep qua ontology
        # source_fields nen doi sang ten that su la (test_b09d2h.py kiem defect_count -> totalDefectQty).
        bat = _Bat()
        PL.logger.addHandler(bat)
        lv = PL.logger.level
        PL.logger.setLevel(logging.DEBUG)
        try:
            got, _ = run(br, {"field": "xyz_metric", "direction": "desc"}, 2, rows=_rows_that())
        finally:
            PL.logger.removeHandler(bat)
            PL.logger.setLevel(lv)
        check("(f) %s field 'xyz_metric' khong khop -> du 4 dong: %s" % (br, got), len(got) == 4)
        check("(f) %s co log 'limit ... bo qua': %s" % (br, bat.msgs),
              any("limit" in m and "bo qua" in m for m in bat.msgs))
    # computed that: ty le actual/plan theo line
    src = [{"lineCode": ln, "planQty": p, "actualQty": a} for ln, p, a, _ in DATA_THAT]

    def st(f):
        return {"plan": {"measure": {"op": "sum", "field": f}, "dimension_fields": {"line": ["lineCode"]}},
                "rows": [dict(r) for r in src]}
    for d, lim, exp in (("asc", 1, [thap]), ("desc", 2, sorted(dat, key=dat.get, reverse=True)[:2])):
        ep = {"type": "computed", "group_by": "line", "order_by": {"field": "tile_x", "direction": d}, "limit": lim,
              "formula": {"metric": "tile_x", "formula": "actual_qty / plan_qty * 100",
                          "variables": {"actual_qty": "actual_qty", "plan_qty": "plan_qty"}}}
        out = _pl()._response_phase({"plan_qty": st("planQty"), "actual_qty": st("actualQty")}, ep)
        got = [r.get("line") for r in out["data"]]
        check("(f) C tile_x %s limit %d -> %s: %s" % (d, lim, exp, got), got == exp)
        ep["order_by"] = {"field": "defect_count", "direction": d}
        out = _pl()._response_phase({"plan_qty": st("planQty"), "actual_qty": st("actualQty")}, ep)
        check("(f) C field khong khop -> du 4 dong: %s" % out["count"], out["count"] == 4)


# ---------------------------------------------------------------- (g) grep/AST
def case_ast():
    with open(PL.__file__, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    goi = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_response_phase":
            for n in ast.walk(node):
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and \
                        n.func.id in ("_apply_limit", "_apply_order_by"):
                    goi.append((n.func.id, n.lineno))
    check("(g) _response_phase khong goi _apply_limit/_apply_order_by truc tiep: %s" % goi, goi == [])


# ---------------------------------------------------------------- (h) dot bien
def case_mutants():
    global fails, total
    goc_cat = PL._sap_roi_cat

    def cu(rows, ob, lim):
        return PL._apply_limit(PL._apply_order_by(rows, ob), lim)

    def enrich_sau(rows, ob, lim):
        # gia lap enrich chay sau: bo cot ty le truoc khi sap
        an = [{k: v for k, v in r.items() if not k.endswith("_percent") and k != "v"} if isinstance(r, dict)
              else r for r in rows] if isinstance(rows, list) else rows
        return goc_cat(an, ob, lim)

    for ten, fake in (("cat khong can sap (ban cu)", cu), ("enrich sau khi sap", enrich_sau)):
        saved = (fails, total)
        PL._sap_roi_cat = fake
        try:
            for fn in (case_values, case_limit, case_field, case_that):
                try:
                    fn()
                except Exception:  # noqa: BLE001
                    fails += 1
        finally:
            PL._sap_roi_cat = goc_cat
        bat = fails > saved[0]
        fails, total = saved
        check("(h) dot bien '%s' -> bo do" % ten, bat)


def main():
    import io
    import contextlib
    for fn in (case_values, case_limit, case_field, case_direction, case_empty, case_that, case_ast):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            check("%s: loi %r" % (fn.__name__, e), False)
    # dot bien in hang loat dong SAI co chu dich -> chi giu dong ket luan (h)
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            case_mutants()
        for ln in buf.getvalue().splitlines():
            if ln.startswith("SAI  (h)"):
                print(ln)
    except Exception as e:  # noqa: BLE001
        check("case_mutants: loi %r" % e, False)
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
    if fails:
        sys.exit(1)


if __name__ == "__main__":
    main()
