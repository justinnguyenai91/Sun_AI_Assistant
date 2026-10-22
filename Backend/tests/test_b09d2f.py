# -*- coding: utf-8 -*-
"""B09d2f — order_by/limit cho adapter gop san, field khong phan biet hoa/thuong, 'ascending', ghi chu thang dien.
Khong Groq / MES / sun_dw.

  (a) oee a=[3,9,5]: desc limit 1 -> [9]; asc limit 2 -> [3,5]; field "A" / " a" cung khop
      (truoc day _apply_order_by long ben duoi lam ten thanh bien cuc bo -> UnboundLocalError bi nuot -> 3 dong)
  (b) wh / supply / views nhu oee; hoi_sau giu nguyen thu tu va so dong (nhieu section)
  (c) limit 0 / -1 / "abc" / None khong cat; True -> 1
  (d) _order_desc: ascending / " ASC " / Ascending / NBSP -> tang; "" / None / descending / thieu -> giam
  (e) field "Month" o nhanh gom nhom lenh SX + ham cap module dung chung cho nhanh computed (khong con ban long)
  (f) cot lan so / chuoi / thieu -> 3 nhom so + chuoi + thieu, khong nem; chua sap that (khong order_by, cot khong
      khop, cot toan thieu) -> khong cat limit + logger.info; _khop_field xet khoa moi dong
  (g) dien thang thieu -> data_notes ghi dung thang + response["thang_khong_du_lieu"]; khong thieu -> khong ghi;
      khoa dong dien == khoa khuon
  (h) dot bien tren ban chep trong mkdtemp -> bo do

Chay:  python tests/test_b09d2f.py   (tu thu muc Backend)
"""
import ast
import contextlib
import io
import logging
import math
import os
import sys
import unittest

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


def adapter_rows(P, adapter, rows, order_by=None, limit=None):
    p = {"adapter": adapter}
    if order_by is not None:
        p["order_by"] = order_by
    if limit is not None:
        p["limit"] = limit
    out = P(None, None, maa.ApiDataAdapter())._response_phase([dict(r) for r in rows], p)
    return out


def vals(out, k="a"):
    return [r.get(k) for r in out["data"]]


A = [{"a": 3, "b": "x"}, {"a": 9, "b": "y"}, {"a": 5, "b": "z"}]


# ---------------------------------------------------------------- (a)
def case_oee(P=Planner):
    out = adapter_rows(P, "oee", A, {"field": "a", "direction": "desc"}, 1)
    check("(a) oee desc limit 1 -> [9]: %s" % vals(out), vals(out) == [9] and out["count"] == 1)
    out = adapter_rows(P, "oee", A, {"field": "a", "direction": "asc"}, 2)
    check("(a) oee asc limit 2 -> [3,5]: %s" % vals(out), vals(out) == [3, 5] and out["count"] == 2)
    for f in ("A", " a", "a\u200b"):
        out = adapter_rows(P, "oee", A, {"field": f, "direction": "desc"})
        check("(a) oee field %r -> [9,5,3]: %s" % (f, vals(out)), vals(out) == [9, 5, 3])
    rows = [{"lineCode": "L1", "oee": 0.5}, {"lineCode": "L2", "oee": 0.8}, {"lineCode": "L3", "oee": 0.2}]
    out = adapter_rows(P, "oee", rows, {"field": "OEE", "direction": "desc"}, 1)
    check("(a) oee field 'OEE' khop khoa 'oee' -> L2: %s" % vals(out, "lineCode"), vals(out, "lineCode") == ["L2"])


# ---------------------------------------------------------------- (b)
def case_adapters(P=Planner):
    for ad in ("wh", "supply", "views", "WH"):
        out = adapter_rows(P, ad, A, {"field": "a", "direction": "desc"}, 1)
        check("(b) %s desc limit 1 -> [9]: %s" % (ad, vals(out)), vals(out) == [9])
    hs = [{"section": "s1", "a": 3}, {"section": "s2", "a": 9}, {"section": "s1", "a": 5}]
    out = adapter_rows(P, "hoi_sau", hs, {"field": "a", "direction": "desc"}, 1)
    check("(b) hoi_sau khong sap / cat: %s" % vals(out), vals(out) == [3, 9, 5] and out["count"] == 3)
    # B09d2f v2: chua sap that thi KHONG cat (cat N dong dau chua sap = bia top N, luat 5)
    out = adapter_rows(P, "oee", A, {"field": "khong_co", "direction": "desc"}, 2)
    check("(b) field khong co -> giu thu tu, khong cat: %s" % vals(out), vals(out) == [3, 9, 5] and out["count"] == 3)
    for f in ("", None, "   ", 5):
        out = adapter_rows(P, "oee", A, {"field": f, "direction": "desc"}, 2)
        check("(b) field %r -> giu thu tu, khong cat: %s" % (f, vals(out)), vals(out) == [3, 9, 5])
    # ca bien N / N+1 cua limit
    for lim, ky in ((3, [9, 5, 3]), (4, [9, 5, 3]), (2, [9, 5])):
        out = adapter_rows(P, "oee", A, {"field": "a", "direction": "desc"}, lim)
        check("(b) limit %d -> %s: %s" % (lim, ky, vals(out)), vals(out) == ky and out["count"] == len(ky))
    # NaN / None / chuoi so co dau phay: NaN va None xuong cuoi o ca hai chieu, khong lam xao tron dong khac
    rows = [{"a": float("nan")}, {"a": 3}, {"a": None}, {"a": "1,200"}, {"a": 5}]
    for d, ky in (("desc", ["1,200", 5, 3]), ("asc", [3, 5, "1,200"])):
        out = adapter_rows(P, "oee", rows, {"field": "a", "direction": d})
        dau = vals(out)[:3]
        check("(b) NaN/None xuong cuoi %s: %s" % (d, vals(out)), dau == ky and out["count"] == 5)


# ---------------------------------------------------------------- (c)
def case_limit(P=Planner):
    for lim in (0, -1, "abc", "", [1]):
        out = adapter_rows(P, "oee", A, {"field": "a", "direction": "desc"}, lim)
        check("(c) limit %r khong cat: %s" % (lim, vals(out)), vals(out) == [9, 5, 3])
    out = adapter_rows(P, "oee", A, {"field": "a", "direction": "desc"})
    check("(c) limit None khong cat: %s" % vals(out), vals(out) == [9, 5, 3])
    out = adapter_rows(P, "oee", A, {"field": "a", "direction": "desc"}, True)
    check("(c) limit True -> 1: %s" % vals(out), vals(out) == [9])
    out = adapter_rows(P, "oee", A, {"field": "a", "direction": "desc"}, "2")
    check("(c) limit '2' -> 2: %s" % vals(out), vals(out) == [9, 5])
    out = adapter_rows(P, "oee", [], {"field": "a"}, 1)
    check("(c) rong -> rong", out == {"data": [], "count": 0})


# ---------------------------------------------------------------- (d)
TANG = ("ascending", " ASC ", "Ascending", "asc", "\xa0asc\xa0", "\u200basc", "ASC\ufeff")
GIAM = ("", None, "descending", "desc", " DESC ", "MISSING", "tang dan", 1, ["asc"], "   ")


def case_direction(P=Planner, od=None):
    od = od or PL._order_desc
    for d in TANG:
        check("(d) _order_desc(%r) = tang" % (d,), od({"field": "a", "direction": d}) is False)
        out = adapter_rows(P, "oee", A, {"field": "a", "direction": d})
        check("(d) oee direction %r -> [3,5,9]: %s" % (d, vals(out)), vals(out) == [3, 5, 9])
    for d in GIAM:
        ob = {"field": "a"} if d == "MISSING" else {"field": "a", "direction": d}
        check("(d) _order_desc(%r) = giam" % (d,), od(ob) is True)
        out = adapter_rows(P, "oee", A, ob)
        check("(d) oee direction %r -> [9,5,3]: %s" % (d, vals(out)), vals(out) == [9, 5, 3])
    check("(d) order_by khong phai dict -> giam", od("asc") is True and od(None) is True)


# ---------------------------------------------------------------- (e)
def case_month_field(P=Planner):
    for f in ("Month", " month", "MONTH"):
        for d, rev in (("desc", True), ("asc", False)):
            p = T.plan(["month"], "2025-10-01", "2026-01-31", order_by={"field": f, "direction": d})
            ms = T.months(T.resp(P, p, T.API))
            check("(e) gom nhom field %r %s: %s" % (f, d, ms), ms == sorted(ms, reverse=rev) and len(ms) == 3)
    rows = [{"Month": "2025-11", "v": 1}, {"Month": "2025-10", "v": 2}, {"Month": "2026-01", "v": 3}]
    out = PL._apply_order_by([dict(r) for r in rows], {"field": "month", "direction": "asc"})
    check("(e) ham module: field 'month' khop khoa 'Month': %s" % [r["v"] for r in out],
          [r["v"] for r in out] == [2, 1, 3])
    check("(e) _khop_field('Month', dong co 'month') = 'month'", PL._khop_field("Month", [{"month": 1}]) == "month")
    check("(e) _khop_field('x', dong khong co) = None", PL._khop_field("x", [{"month": 1}]) is None)
    check("(e) _khop_field tren dong khong phai dict = None", PL._khop_field("a", ["a", 1]) is None)
    # nhanh computed va gom nhom dung chung ham cap module: khong con dinh nghia long trong _response_phase
    with open(T.PLANNER_PY, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    long = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_response_phase":
            long = [n.name for n in ast.walk(node) if isinstance(n, ast.FunctionDef)
                    and n.name in ("_apply_order_by", "_apply_limit")]
    check("(e) khong con _apply_order_by/_apply_limit long: %s" % long, long == [])
    check("(e) co ham cap module", callable(getattr(PL, "_apply_order_by", None))
          and callable(getattr(PL, "_apply_limit", None)))


# ---------------------------------------------------------------- (f)
class _Mixed(unittest.TestCase):
    P = Planner

    def runTest(self):
        # chua sap that + co limit -> logger.info noi ro limit bi bo qua (de doc log biet vi sao ra du dong)
        with self.assertLogs(sys.modules[self.P.__module__].logger.name, level="INFO") as cm:
            out = adapter_rows(self.P, "oee", A, None, 1)
        self.assertEqual(vals(out), [3, 9, 5])
        self.assertTrue(any("limit" in m.lower() for m in cm.output), cm.output)


def case_mixed(P=Planner):
    mod = sys.modules[P.__module__]
    out = adapter_rows(P, "oee", [{"a": 3}, {"a": "x"}, {"a": 5}], {"field": "a", "direction": "desc"})
    check("(f) [3,'x',5] desc -> [5,3,'x']: %s" % vals(out), vals(out) == [5, 3, "x"])
    oee = [{"line": "L1", "oee": 80}, {"line": "L2", "oee": "N/A"}, {"line": "L3", "oee": 95},
           {"line": "L4", "oee": 60}]
    out = adapter_rows(P, "oee", oee, {"field": "oee", "direction": "desc"}, 1)
    check("(f) oee [80,'N/A',95,60] desc limit 1 -> [95]: %s" % vals(out, "oee"), vals(out, "oee") == [95])
    out = adapter_rows(P, "oee", oee, {"field": "oee", "direction": "asc"}, 2)
    check("(f) oee lan asc limit 2 -> [60,80]: %s" % vals(out, "oee"), vals(out, "oee") == [60, 80])
    out = adapter_rows(P, "oee", oee, {"field": "oee", "direction": "asc"})
    check("(f) chuoi sau so ca khi asc: %s" % vals(out, "oee"), vals(out, "oee") == [60, 80, 95, "N/A"])
    m = [{"month": "2026-02"}, {"month": None}, {"month": "2026-01"}]
    out = adapter_rows(P, "oee", m, {"field": "month", "direction": "asc"})
    check("(f) month asc -> 01, 02, None: %s" % vals(out, "month"), vals(out, "month") == ["2026-01", "2026-02", None])
    out = adapter_rows(P, "oee", m, {"field": "month", "direction": "desc"})
    check("(f) month desc -> 02, 01, None: %s" % vals(out, "month"), vals(out, "month") == ["2026-02", "2026-01", None])
    # cung nhom chuoi: sap theo chieu; so ±inf la so, NaN la thieu
    rows = [{"a": "b"}, {"a": float("inf")}, {"a": "a"}, {"a": float("nan")}, {"a": float("-inf")}, {"a": 1}]
    out = mod._apply_order_by([dict(r) for r in rows], {"field": "a", "direction": "desc"})
    v = [r["a"] for r in out]
    check("(f) ±inf la so, chuoi giam, NaN cuoi: %s" % v,
          v[:5] == [float("inf"), 1, float("-inf"), "b", "a"] and math.isnan(v[5]))
    out = mod._apply_order_by([{"a": " "}, {"a": "x"}, {"a": ""}, {"a": 2}], {"field": "a", "direction": "asc"})
    check("(f) o trong la thieu, xuong cuoi: %s" % [r["a"] for r in out], [r["a"] for r in out] == [2, "x", " ", ""])
    # dong khong phai dict xuong cuoi, khong nem
    out = mod._apply_order_by([None, {"a": "x"}, 7, {"a": 2}], {"field": "a", "direction": "asc"})
    check("(f) khong phai dict cuoi: %s" % out, out == [{"a": 2}, {"a": "x"}, None, 7])
    # dong bang nhau giu thu tu goc (on dinh) o ca hai chieu
    eq = [{"k": 1, "a": 5}, {"k": 2, "a": 5}, {"k": 3, "a": "z"}, {"k": 4, "a": "z"}]
    for d in ("asc", "desc"):
        out = mod._apply_order_by([dict(r) for r in eq], {"field": "a", "direction": d})
        check("(f) on dinh %s: %s" % (d, [r["k"] for r in out]), [r["k"] for r in out] == [1, 2, 3, 4])
    # chua sap that -> khong cat
    out = adapter_rows(P, "oee", A, None, 1)
    check("(f) khong order_by + limit 1 -> du 3 dong: %s" % vals(out), out["count"] == 3)
    out = adapter_rows(P, "oee", [{"a": None}, {"a": float("nan")}, {"a": None}], {"field": "a"}, 1)
    check("(f) cot toan thieu + limit 1 -> du 3 dong: %s" % out["count"], out["count"] == 3)
    ok = mod._sap_theo([{"a": 1}], {"field": "zz"})[1] is False and mod._sap_theo([{"a": 1}], {"field": "a"})[1]
    check("(f) _sap_theo bao dung da_sap_that", ok)
    # _khop_field xet khoa moi dong: dong tong dau thieu cot van sap duoc
    rows = [{"line": "TONG"}, {"line": "L1", "oee": 80}, {"line": "L2", "oee": 95}]
    out = adapter_rows(P, "oee", rows, {"field": "OEE", "direction": "desc"}, 1)
    check("(f) dong dau thieu cot -> van sap, top 1 = L2: %s" % vals(out, "line"), vals(out, "line") == ["L2"])
    check("(f) _khop_field khoa chi o dong 2", mod._khop_field("Oee", [{"x": 1}, 5, {"oee": 2}]) == "oee")
    t = _Mixed()
    t.P = P
    r = unittest.TestResult()
    t.run(r)
    check("(f) bo limit khi chua sap -> logger.info: %s" % [str(e[1])[:200] for e in r.failures + r.errors],
          r.wasSuccessful())


# ---------------------------------------------------------------- (g)
def case_note(P=Planner):
    data_notes.begin()
    p = T.plan(["month"], "2025-10-01", "2026-01-31")
    full = T.full(P, p, T.API)
    notes = data_notes.snapshot()["notes"]
    check("(g) thang_khong_du_lieu = ['2025-12']: %s" % full.get("thang_khong_du_lieu"),
          full.get("thang_khong_du_lieu") == ["2025-12"])
    check("(g) mot ghi chu nhac 2025-12: %s" % notes,
          len(notes) == 1 and "2025-12" in notes[0][0] and "2025-12" in notes[0][1]
          and "không có dữ liệu" in notes[0][0])
    tong = [r for r in full["data"] if isinstance(r, dict)]
    khuon = set(tong[0].keys()) if tong else set()
    dien = [r for r in tong if r.get("month") == "2025-12"]
    check("(g) dong dien co khoa == khuon: %s" % (dien and set(dien[0].keys()) ^ khuon),
          len(dien) == 1 and set(dien[0].keys()) == khuon)
    warn = data_notes.warnings(True, False)
    check("(g) warnings() dua ghi chu vao cau tra loi: %s" % warn, any("2025-12" in w for w in warn))

    data_notes.begin()
    p = T.plan(["month"], "2025-10-01", "2025-11-30")
    full = T.full(P, p, T.API[:2])
    check("(g) du thang -> khong ghi chu: %s" % data_notes.snapshot()["notes"], data_notes.snapshot()["notes"] == [])
    check("(g) du thang -> khong co khoa thang_khong_du_lieu", "thang_khong_du_lieu" not in full)
    data_notes.begin()


# ---------------------------------------------------------------- (h) dot bien
MUTANTS = (
    ("_khop_field bo chuan hoa",
     "    k = _norm_dim(field)\n",
     "    k = field\n", (case_month_field, case_oee)),
    ("_order_desc so bang 'asc'",
     "return not str(ob.get(\"direction\") or \"desc\").strip(_EDGE).lower().startswith(\"asc\")",
     "return str(ob.get(\"direction\") or \"desc\").strip(_EDGE).lower() != \"asc\"", (case_direction,)),
    # BAI56 (cau nguoi dung chi o khung_tra_loi): ghi chu di qua data_notes.ghi_cau(ma, ...) thay vi mark_note(vi, en)
    ("bo ghi chu thang dien",
     "data_notes.ghi_cau(\"pl_thang_trong_pad\", ds=_ds)",
     "(lambda *a, **k: None)(\"pl_thang_trong_pad\", ds=_ds)", (case_note,)),
    ("adapter bo sap/cat",
     "            rows = _sap_roi_cat(rows, execution_plan.get(\"order_by\"), execution_plan.get(\"limit\"))\n",
     "            pass\n", (case_oee, case_adapters)),
    ("adapter cat ca khi chua sap",
     "            rows = _sap_roi_cat(rows, execution_plan.get(\"order_by\"), execution_plan.get(\"limit\"))\n",
     "            rows = _apply_limit(_apply_order_by(rows, execution_plan.get(\"order_by\")), execution_plan.get(\"limit\"))\n",
     (case_adapters, case_mixed)),
    ("_sap_roi_cat cat khong can ok",
     "    if ok:\n        return _apply_limit(rows, lim)\n",
     "    return _apply_limit(rows, lim)\n", (case_mixed,)),
    ("chuoi truoc so",
     "return [r for _, r in so_s] + [r for _, r in chu_s] + thieu, True",
     "return [r for _, r in chu_s] + [r for _, r in so_s] + thieu, True", (case_mixed,)),
    ("thieu dung dau",
     "return [r for _, r in so_s] + [r for _, r in chu_s] + thieu, True",
     "return thieu + [r for _, r in so_s] + [r for _, r in chu_s], True", (case_mixed,)),
    ("cot toan thieu van coi la da sap",
     "    if not so and not chu:\n",
     "    if False:\n", (case_mixed,)),
    ("_khop_field chi dong dau",
     "    keys = dict.fromkeys(k for r in rows if isinstance(r, dict) for k in r.keys())\n",
     "    keys = dict.fromkeys(next((r for r in rows if isinstance(r, dict)), {}).keys())\n", (case_mixed,)),
    ("bo logger.info khi bo limit",
     "        logger.info(\"limit %r bo qua",
     "        logger.debug(\"limit %r bo qua", (case_mixed,)),
    ("hoi_sau cung sap/cat",
     "        if ad == \"hoi_sau\":\n",
     "        if False:\n", (case_adapters,)),
    ("NaN khong coi nhu thieu",
     "if f is None or math.isnan(f):",
     "if f is None:", (case_adapters,)),
)


def case_mutants():
    global fails, total
    with open(T.PLANNER_PY, "rb") as fh:
        src = fh.read().decode("utf-8")
    for i, (ten, old, new, cases) in enumerate(MUTANTS):
        if old not in src:
            check("(h) %s: tim thay doan nguon" % ten, False)
            continue
        P = T.load_from_source(src.replace(old, new, 1).encode("utf-8"), "planner_mut_b09d2f_%d" % i)
        mod = sys.modules[P.__module__]
        saved = (fails, total)
        with contextlib.redirect_stdout(io.StringIO()):
            for fn in cases:
                try:
                    if fn is case_direction:
                        fn(P, mod._order_desc)
                    else:
                        fn(P)
                except Exception:  # noqa: BLE001
                    fails += 1
        bat = fails > saved[0]
        fails, total = saved
        check("(h) dot bien '%s' -> bo do" % ten, bat)


def main():
    logging.disable(logging.NOTSET)
    for fn in (case_oee, case_adapters, case_limit, case_direction, case_month_field, case_mixed, case_note,
               case_mutants):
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
