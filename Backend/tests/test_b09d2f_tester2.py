"""B09d2f tester vong 2 — sap 3 nhom so / chuoi / thieu + chi cat limit khi da sap that.

Khong Groq / MES / sun_dw. Dot bien tren ban chep planner.py trong tempfile.mkdtemp() (qua
test_fill_thang_b09d2d_tester.load_from_source, xoa dung thu muc do).

  (1) nhom so: int/float/Decimal/"95"/"1,200"/bool/+-inf; chuoi so "95" la so (top 1 giam = "95" > 80)
  (2) nhom thieu: None/NaN/"nan"/"NaN"/""/khoang trang/NBSP/Decimal NaN/dong khong phai dict -> cuoi o ca asc/desc
  (3) nhom chuoi: sau so, truoc thieu o ca hai chieu; chuoi sap theo chieu
  (4) on dinh: gia tri bang nhau (so / chuoi / thieu) giu thu tu goc o ca asc/desc
  (5) limit: > so dong, True -> 1, "2" -> 2, 0/-1/"abc"/None/False -> du dong
  (6) field hoa/thuong/khoang trang/NBSP khop khoa dong
  (7) dong thieu cot o dau/cuoi khong lam hong top-N
  (8) "top 3 line OEE thap nhat" qua tool_selector.to_semantic_plan -> DecisionEngine -> QueryBuilder -> khong cat bia
  (9) cot chi co chuoi (thang) + limit -> van cat (da sap that); cot toan thieu -> khong cat
  (10) dot bien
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


def mod_of(P):
    return sys.modules[P.__module__]


def ad(P, rows, ob=None, lim=None, adapter="oee"):
    p = {"adapter": adapter, "order_by": ob, "limit": lim}
    data = [dict(r) if isinstance(r, dict) else r for r in rows]
    return P(None, None, maa.ApiDataAdapter())._response_phase(data, p)


def av(rows, k="a"):
    return [r.get(k) if isinstance(r, dict) else r for r in rows]


def same(a, b):
    """So sanh co NaN (NaN == NaN)."""
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if isinstance(x, float) and isinstance(y, float) and x != x and y != y:
            continue
        if type(x) is not type(y) or x != y:
            return False
    return True


# ---------------------------------------------------------------- (1)
def case_numbers(P=Planner):
    m = mod_of(P)
    rows = [{"a": 80}, {"a": "95"}, {"a": Decimal("90.5")}, {"a": 70.25}, {"a": "1,200"}, {"a": True}]
    out, ok = m._sap_theo([dict(r) for r in rows], {"field": "a", "direction": "desc"})
    check("(1) so lan kieu giam: %s" % av(out), ok and same(av(out), ["1,200", "95", Decimal("90.5"), 80, 70.25, True]))
    out, ok = m._sap_theo([dict(r) for r in rows], {"field": "a", "direction": "asc"})
    check("(1) so lan kieu tang: %s" % av(out), ok and same(av(out), [True, 70.25, 80, Decimal("90.5"), "95", "1,200"]))
    o = ad(P, [{"line": "L1", "oee": 80}, {"line": "L2", "oee": "95"}, {"line": "L3", "oee": 60}],
           {"field": "oee", "direction": "desc"}, 1)
    check("(1) chuoi so '95' la so: top 1 giam = L2: %s" % av(o["data"], "line"), av(o["data"], "line") == ["L2"])
    out, _ = m._sap_theo([{"a": 1}, {"a": float("-inf")}, {"a": float("inf")}, {"a": "x"}],
                         {"field": "a", "direction": "asc"})
    check("(1) +-inf la so, asc: %s" % av(out), av(out) == [float("-inf"), 1, float("inf"), "x"])
    out, _ = m._sap_theo([{"a": False}, {"a": 0.5}, {"a": True}], {"field": "a", "direction": "desc"})
    check("(1) bool la 0/1: %s" % av(out), av(out) == [True, 0.5, False])


# ---------------------------------------------------------------- (2)
MISS = [None, float("nan"), "nan", "NaN", "", "   ", " ", Decimal("NaN")]


def case_missing(P=Planner):
    m = mod_of(P)
    for d in ("asc", "desc"):
        rows = [{"a": x} for x in MISS[:4]] + [{"a": 5}] + [{"a": x} for x in MISS[4:]] + ["rac", None, {"a": 7}]
        out, ok = m._sap_theo(list(rows), {"field": "a", "direction": d})
        dau = av(out)[:2]
        check("(2) %s: hai so dung dau: %s" % (d, dau), ok and dau == ([5, 7] if d == "asc" else [7, 5]))
        duoi = out[2:]
        ky = [r for r in rows if not (isinstance(r, dict) and r.get("a") in (5, 7))]
        check("(2) %s: thieu + khong dict cuoi, giu thu tu goc" % d, len(duoi) == len(ky)
              and all(x is y for x, y in zip(duoi, ky)))
    o = ad(P, [{"line": "L%d" % i, "oee": x} for i, x in enumerate(MISS)] + [{"line": "LX", "oee": 1}],
           {"field": "oee", "direction": "asc"}, 1)
    check("(2) top 1 tang khong lay o trong/NaN: %s" % av(o["data"], "line"), av(o["data"], "line") == ["LX"])


# ---------------------------------------------------------------- (3)
def case_strings(P=Planner):
    m = mod_of(P)
    rows = [{"a": "b"}, {"a": None}, {"a": 3}, {"a": "a"}, {"a": "N/A"}, {"a": 9}]
    out, _ = m._sap_theo(list(rows), {"field": "a", "direction": "asc"})
    check("(3) asc: so, chuoi tang, thieu: %s" % av(out), av(out) == [3, 9, "N/A", "a", "b", None])
    out, _ = m._sap_theo(list(rows), {"field": "a", "direction": "desc"})
    check("(3) desc: so, chuoi giam, thieu: %s" % av(out), av(out) == [9, 3, "b", "a", "N/A", None])
    o = ad(P, rows, {"field": "a", "direction": "desc"}, 2)
    check("(3) top 2 giam chi lay so: %s" % av(o["data"]), av(o["data"]) == [9, 3])


# ---------------------------------------------------------------- (4)
def case_stable(P=Planner):
    m = mod_of(P)
    rows = [{"k": 1, "a": 5}, {"k": 2, "a": "z"}, {"k": 3, "a": None}, {"k": 4, "a": 5}, {"k": 5, "a": "z"},
            {"k": 6, "a": None}, {"k": 7, "a": 5.0}, {"k": 8, "a": Decimal(5)}]
    for d in ("asc", "desc"):
        out, _ = m._sap_theo(list(rows), {"field": "a", "direction": d})
        check("(4) on dinh %s: %s" % (d, av(out, "k")), av(out, "k") == [1, 4, 7, 8, 2, 5, 3, 6])
    o = ad(P, rows, {"field": "a", "direction": "desc"}, 2)
    check("(4) top 2 khi bang nhau lay theo thu tu goc: %s" % av(o["data"], "k"), av(o["data"], "k") == [1, 4])


# ---------------------------------------------------------------- (5)
def case_limit(P=Planner):
    R = [{"a": 3}, {"a": 9}, {"a": 5}]
    ob = {"field": "a", "direction": "desc"}
    for lim, n in ((10, 3), (3, 3), (True, 1), ("2", 2), (2.9, 2), (0, 3), (-1, 3), ("abc", 3), (None, 3),
                   (False, 3), ([1], 3)):
        o = ad(P, R, ob, lim)
        check("(5) limit %r -> %d dong: %s" % (lim, n, av(o["data"])), o["count"] == n
              and av(o["data"]) == [9, 5, 3][:n])
    o = ad(P, [], ob, 1)
    check("(5) bang trong", o == {"data": [], "count": 0})
    o = ad(P, R, None, True)
    check("(5) limit True khong order_by -> khong cat", o["count"] == 3 and av(o["data"]) == [3, 9, 5])


# ---------------------------------------------------------------- (6)
def case_field(P=Planner):
    R = [{"line": "L1", "oee_pct": 80}, {"line": "L2", "oee_pct": 95}, {"line": "L3", "oee_pct": 60}]
    for f in ("oee_pct", "OEE_PCT", " oee_pct ", "Oee_Pct", "oee_pct "):
        o = ad(P, R, {"field": f, "direction": "asc"}, 1)
        check("(6) field %r -> L3: %s" % (f, av(o["data"], "line")), av(o["data"], "line") == ["L3"])
    o = ad(P, [{"line": "L1", "Tiến độ %": 50.0}, {"line": "L2", "Tiến độ %": 99.5}], {"field": "tiến độ %"}, 1,
           adapter="views")
    check("(6) field tieng Viet hoa/thuong (views): %s" % av(o["data"], "line"), av(o["data"], "line") == ["L2"])


# ---------------------------------------------------------------- (7)
def case_total_row(P=Planner):
    body = [{"line": "L1", "oee": 80}, {"line": "L2", "oee": 95}, {"line": "L3", "oee": 60}]
    for ten, rows in (("dau", [{"line": "TONG"}] + body), ("cuoi", body + [{"line": "TONG"}]),
                      ("dau + khong dict", ["ghi chu", {"line": "TONG"}] + body)):
        o = ad(P, rows, {"field": "OEE", "direction": "desc"}, 2)
        check("(7) dong thieu cot o %s -> top 2 = L2, L1: %s" % (ten, av(o["data"], "line")),
              av(o["data"], "line") == ["L2", "L1"])
        o = ad(P, rows, {"field": "oee", "direction": "asc"})
        check("(7) %s, khong limit -> du dong, dong thieu cot cuoi: %s" % (ten, o["count"]),
              o["count"] == len(rows) and av(o["data"], "line")[:3] == ["L3", "L1", "L2"])


# ---------------------------------------------------------------- (8)
def _schema_plan(text, args):
    from app.planner import tool_selector as TS
    from app.planner.decision_engine import DecisionEngine
    from app.planner.query_builder import QueryBuilder

    sp = TS.to_semantic_plan({"tool": "oee", "entity": "oee", "args": args}, text)
    return QueryBuilder().build(DecisionEngine().decide(sp))


def case_schema(P=Planner):
    rows = [{"line": "L%d" % i, "oee_pct": v} for i, v in enumerate([80, 95, 60, 70, None, "N/A"], 1)]
    ep = _schema_plan("top 3 line OEE thấp nhất tháng 9",
                      {"factory": "FAC01", "from": "2026-09-01", "to": "2026-09-30", "group_by": ["line"], "top": 3})
    # B09d2h: tool_selector nay dat order_by khi "top" + metric + chieu ro ("OEE thap nhat" -> oee asc). Dong OEE
    # mang oee_pct, ontology oee chua co source_fields -> khong khop -> van du dong (kiem ngay duoi), khong bia.
    check("(8) ke hoach schema: adapter oee, limit 3, order_by rong hoac oee asc: %s"
          % {k: ep.get(k) for k in ("adapter", "limit", "order_by")},
          ep.get("adapter") == "oee" and ep.get("limit") == 3
          and ep.get("order_by") in (None, {"field": "oee", "direction": "asc"}))
    o = P(None, None, maa.ApiDataAdapter())._response_phase([dict(r) for r in rows], ep)
    check("(8) top 3 thap nhat khong order_by -> du 6 dong, khong bia L1-L3: %s" % av(o["data"], "line"),
          o["count"] == 6 and av(o["data"], "line") == ["L1", "L2", "L3", "L4", "L5", "L6"])
    ep2 = dict(ep, order_by={"field": "OEE_pct", "direction": "ascending"})
    o = P(None, None, maa.ApiDataAdapter())._response_phase([dict(r) for r in rows], ep2)
    check("(8) co order_by tang -> top 3 = L3, L4, L1: %s" % av(o["data"], "line"),
          av(o["data"], "line") == ["L3", "L4", "L1"])
    ep3 = _schema_plan("top 2 line DJVN cuối năm",
                       {"factory": "DJVN1", "from": "2025-12-31", "to": "2026-01-01", "group_by": ["line"], "top": 2})
    o = P(None, None, maa.ApiDataAdapter())._response_phase([dict(r) for r in rows], ep3)
    check("(8) DJVN1 ranh nam 31/12-01/01, top 2 khong order_by -> du dong: %s" % o["count"], o["count"] == 6)


# ---------------------------------------------------------------- (9)
def case_sorted_flag(P=Planner):
    m = mod_of(P)
    M = [{"month": "2026-02"}, {"month": "2025-12"}, {"month": "2026-01"}]
    o = ad(P, M, {"field": "month", "direction": "desc"}, 1)
    check("(9) cot chi chuoi (thang) + limit 1 desc -> 2026-02: %s" % av(o["data"], "month"),
          av(o["data"], "month") == ["2026-02"])
    o = ad(P, M, {"field": "month", "direction": "asc"}, 2)
    check("(9) ranh nam asc limit 2 -> 2025-12, 2026-01: %s" % av(o["data"], "month"),
          av(o["data"], "month") == ["2025-12", "2026-01"])
    for vals in ([None, None], ["", " "], [float("nan"), "nan"]):
        o = ad(P, [{"a": v} for v in vals] + [{"b": 1}], {"field": "a"}, 1)
        check("(9) cot toan thieu %r -> khong cat: %s" % (vals, o["count"]), o["count"] == 3)
    check("(9) _sap_theo rows khong phai list -> (rows, False)",
          m._sap_theo("abc", {"field": "a"}) == ("abc", False) and m._sap_theo(None, {"field": "a"}) == (None, False))
    check("(9) moi dong khong phai dict -> khong cat",
          m._sap_roi_cat([1, 2, 3], {"field": "a"}, 1) == [1, 2, 3])


# ---------------------------------------------------------------- (10) dot bien
MUTANTS = (
    ("o trong thanh chuoi", "if v is not None and not (isinstance(v, str) and not v.strip()):",
     "if v is not None:", (case_missing,)),
    ("chuoi khong theo chieu", "chu_s = sorted(chu, key=lambda t: t[0], reverse=reverse)",
     "chu_s = sorted(chu, key=lambda t: t[0])", (case_strings,)),
    # B65-1 (B09d2fv): chuoi doc qua chi_so.so_bang; dot bien bo chi_so -> "1,200" roi nhom chuoi
    ("chuoi bo qua chi_so", "f = _chi_so.so_bang(v)", "f = None", (case_numbers,)),
    ("cot chi chuoi coi la chua sap", "    if not so and not chu:\n", "    if not so:\n", (case_sorted_flag,)),
    ("so sap khong on dinh (desc dao)", "so_s = sorted(so, key=lambda t: t[0], reverse=reverse)",
     "so_s = sorted(so, key=lambda t: t[0])[::-1] if reverse else sorted(so, key=lambda t: t[0])", (case_stable,)),
    ("NaN la so", "if f is None or math.isnan(f):", "if f is None:", (case_missing,)),
    ("adapter cat khi chua sap",
     "            rows = _sap_roi_cat(rows, execution_plan.get(\"order_by\"), execution_plan.get(\"limit\"))\n",
     "            rows = _apply_limit(_apply_order_by(rows, execution_plan.get(\"order_by\")), execution_plan.get(\"limit\"))\n",
     (case_schema,)),
    ("_khop_field chi dong dau",
     "    keys = dict.fromkeys(k for r in rows if isinstance(r, dict) for k in r.keys())\n",
     "    keys = dict.fromkeys(next((r for r in rows if isinstance(r, dict)), {}).keys())\n", (case_total_row,)),
)


def case_mutants():
    global fails, total
    with open(T.PLANNER_PY, "rb") as fh:
        src = fh.read().decode("utf-8")
    for i, (ten, old, new, cases) in enumerate(MUTANTS):
        if old not in src:
            check("(10) %s: tim thay doan nguon" % ten, False)
            continue
        P = T.load_from_source(src.replace(old, new, 1).encode("utf-8"), "planner_mut_b09d2f_t2_%d" % i)
        saved = (fails, total)
        with contextlib.redirect_stdout(io.StringIO()):
            for fn in cases:
                try:
                    fn(P)
                except Exception:  # noqa: BLE001
                    fails += 1
        bat = fails > saved[0]
        fails, total = saved
        check("(10) dot bien '%s' -> bo do" % ten, bat)


def main():
    logging.disable(logging.WARNING)
    for fn in (case_numbers, case_missing, case_strings, case_stable, case_limit, case_field, case_total_row,
               case_schema, case_sorted_flag, case_mutants):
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
