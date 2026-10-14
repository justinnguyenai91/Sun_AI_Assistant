# -*- coding: utf-8 -*-
"""B65-1 luot 3 — khong Groq / MES / sun_dw.

  (1) chi_so.so_bang: "95,5" = 95.5 (VN), "1,200" = 1200 (EN, giu nhu cu), "0,125" = 0.125
  (2) synthesis._num doc qua chi_so: "95,5" -> 95.5 (truoc 955); moi chuoi EN / so ra y het ban 12273de
  (3) prompt synthesis: vi du OEE dung dinh nghia ontology (OA x OP x OQ), het "Tỷ lệ đạt x Chất lượng"
  (4) B09d2fv: _sap_theo xep "95,5" dung cho; "1,200" van la so lon; nan -> thieu; "abc" -> nhom chuoi
  (5) B09d2cv(1): nhanh group_by list xep hang theo % SAU enrich_rows, cat limit lay dung N dong % thap nhat
  (6) B09d2dv (vong sua): limit / order_by cot khac month -> xep + cat CHI tren dong that; thang trong neu rieng
      (ghi chu + thang_khong_du_lieu), khong chen dong 0; limit/order_by rac, bang rong, goi thang -> khong vo
  (7) eval: checker ty_le_gop (Σtu ÷ Σmau, du lieu gia) + chuoi H437 nap duoc

Chay:  python tests/test_b65_1_luot3.py   (tu thu muc Backend)
"""
import copy
import os
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
sys.path.insert(0, os.path.join(BACKEND, "tests", "eval"))

import test_fill_thang_b09d2d_tester as T  # noqa: E402  (bo gia + du lieu; main() khong chay)
from app.adapters import mes_api_adapter as maa  # noqa: E402
from app.ai import synthesis  # noqa: E402
from app.planner import chi_so  # noqa: E402
from app.planner import planner as PL  # noqa: E402
from app.planner.planner import Planner  # noqa: E402

C = T.C
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


# ---------------------------------------------------------------- (1)
def case_so_bang():
    for v, want in (("95,5", 95.5), ("1,200", 1200.0), ("0,125", 0.125), ("12,50", 12.5), ("1,234,567", 1234567.0),
                    ("1,234.5", 1234.5), ("-1,200", -1200.0), ("1,200%", 1200.0), ("​1,200", 1200.0),
                    ("95%", 95.0), ("100,004", 100004.0), ("100,0", 100.0), (95, 95.0), (None, None),
                    (True, None), ("abc", None), ("", None), ("1,2,3", None)):
        got = chi_so.so_bang(v)
        check("(1) so_bang(%r) = %r" % (v, want), got == want, got)


# ---------------------------------------------------------------- (2)
def _num_cu(v):
    """synthesis._num ban 12273de, chep nguyen de so chuoi EN khong doi."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        t = v.strip().rstrip("%").replace(",", "")
        try:
            return float(t)
        except ValueError:
            return None
    return None


def case_num():
    for v, want in (("95,5", 95.5), ("95,5%", 95.5), ("0,5", 0.5), ("12,25", 12.25)):
        got = synthesis._num(v)
        check("(2) _num(%r) = %r (truoc %r)" % (v, want, _num_cu(v)), got == want, got)
    en = ("0", "1", "-1", "+2", "95.5", "82.24%", " 82.24 % ", "1,200", "1,234,567", "1,234.5", "12,345.67",
          "100", "100.004", "130", "1e5", "-2.5e3", ".25", "7.", "00012.50", "1_000", " 42.0 ", "abc", "", "%",
          "N/A", "-", 0, 1, -3, 95.5, 1e9, None, True, False, [], {})
    for v in en:
        a, b = synthesis._num(v), _num_cu(v)
        check("(2) EN %r khong doi" % (v,), a == b, (a, b))
    # tong SL lo / NG (min/max cung dung _num): bang VN
    rows = [{"SL lô": "1,200", "NG": "12,5"}, {"SL lô": 800, "NG": "7,5"}]
    lot = sum(synthesis._num(r.get("SL lô")) or 0 for r in rows)
    ng = sum(synthesis._num(r.get("NG")) or 0 for r in rows)
    check("(2) tong SL lo 2000 / NG 20", (lot, ng) == (2000.0, 20.0), (lot, ng))


# ---------------------------------------------------------------- (3)
def case_prompt():
    with open(os.path.join(BACKEND, "app", "ai", "synthesis.py"), encoding="utf-8") as fh:
        src = fh.read()
    check("(3) het vi du 'Tỷ lệ đạt x Chất lượng'", "Tỷ lệ đạt x Chất lượng" not in src)
    check("(3) het vi du 'Achievement x Yield'", "Achievement x Yield" not in src)
    check("(3) vi du OEE = OA x OP x OQ (vi + en, 2 prompt)", src.count("OEE = OA x OP x OQ") == 4,
          src.count("OEE = OA x OP x OQ"))


# ---------------------------------------------------------------- (4)
def case_sap():
    rows = [{"a": "95,5", "k": 1}, {"a": 100, "k": 2}, {"a": "96", "k": 3}, {"a": "1,200", "k": 4},
            {"a": "nan", "k": 5}, {"a": "abc", "k": 6}, {"a": None, "k": 7}, {"a": "95%", "k": 8}]
    out, ok = PL._sap_theo(copy.deepcopy(rows), {"field": "a", "direction": "desc"})
    ks = [r["k"] for r in out]
    check("(4) desc: 1200, 100, 96, 95.5, 95pct, chuoi, thieu %r" % ks, ok and ks == [4, 2, 3, 1, 8, 6, 5, 7], ks)
    out, ok = PL._sap_theo(copy.deepcopy(rows), {"field": "a", "direction": "asc"})
    ks = [r["k"] for r in out]
    check("(4) asc: 95pct, 95.5, 96, 100, 1200 %r" % ks, ok and ks[:5] == [8, 1, 3, 2, 4], ks)
    # top 1 thap nhat qua _sap_roi_cat: "95,5" truoc day doc 955 -> L1 bi day xuong
    top = PL._sap_roi_cat([{"line": "L1", "oee": "95,5"}, {"line": "L2", "oee": "96,1"}],
                          {"field": "oee", "direction": "asc"}, 1)
    check("(4) top 1 thap nhat = L1 (95,5)", [r["line"] for r in top] == ["L1"], top)
    for bad in ([], None, "x", [None, "rac", 3]):
        try:
            PL._sap_theo(bad, {"field": "a"})
        except Exception as e:  # noqa: BLE001
            check("(4) dau vao rac %r khong vo %r" % (bad, e), False)


# ---------------------------------------------------------------- (5)
def _rows_model():
    # M1 90 %, M2 100 %, M3 50 %, M4 75 % — thu tu goc khong theo %
    return [C.po(1, "L1", "M1", "2025-10-15", 100, 90, 30), C.po(2, "L1", "M2", "2025-10-16", 50, 50, 30),
            C.po(3, "L2", "M3", "2025-10-17", 200, 100, 30), C.po(4, "L2", "M4", "2025-10-18", 40, 30, 30)]


def _ma_model(r):
    return r.get("modelCode") or r.get("model") or r.get("modelName")


def case_xep_hang():
    ob = {"field": "plan_attainment_percent", "direction": "asc"}
    p = T.plan(["model"], "2025-10-01", "2025-10-31", order_by=ob, limit=2)
    out = T.resp(Planner, p, _rows_model())
    got = [(_ma_model(r), r.get("plan_attainment_percent")) for r in out]
    check("(5) top 2 pct dat thap nhat = M3 (50), M4 (75) %r" % got, [g[0] for g in got] == ["M3", "M4"], got)
    p = T.plan(["model"], "2025-10-01", "2025-10-31", order_by=dict(ob, direction="desc"), limit=1)
    out = T.resp(Planner, p, _rows_model())
    check("(5) top 1 cao nhat = M2", [_ma_model(r) for r in out] == ["M2"], out)


# ---------------------------------------------------------------- (6)
def _tong(rows):
    return {m: (r.get("totalPlanQty"), r.get("totalActualQty")) for r in rows if isinstance(r, dict)
            for m in [r.get("month")]}


def case_dien_thang():
    from app.adapters import data_notes
    goc = _tong(T.resp(Planner, T.plan("month", "2025-10-01", "2026-01-31"), T.API))
    # B65-1 vong sua: "thang san luong thap nhat" chi xep tren thang that -> 2026-01 (99); thang 12 trong chi neu
    # rieng (meta + ghi chu), KHONG la dong 0 trong bang xep hang
    for nguon, rows in (("API", T.API), ("KHO", T.KHO)):
        x = Planner(None, None, maa.ApiDataAdapter())
        p = T.plan("month", "2025-10-01", "2026-01-31", order_by={"field": "totalActualQty", "direction": "asc"},
                   limit=1)
        data_notes.begin()
        r0 = x._response_phase([dict(d) for d in rows], p)
        d0 = copy.deepcopy(r0["data"])
        r = x._fill_missing_periods(r0, p)
        notes = data_notes.snapshot()["notes"]
        check("(6) %s thap nhat limit 1 = 2026-01 (thang that) %r" % (nguon, T.months(r["data"])),
              T.months(r["data"]) == ["2026-01"] and r["data"] == d0
              and r.get("thang_khong_du_lieu") == ["2025-12"] and r.get("count") == 1, r)
        check("(6) %s ghi chu thang 12 khong tham gia xep hang" % nguon,
              any("2025-12" in n[0] and "không tham gia xếp hạng" in n[0] for n in notes), notes)
    # limit 2 asc: 2 thang THAT thap nhat (01, 11); khong dong 0 nao
    p = T.plan("month", "2025-10-01", "2026-01-31", order_by={"field": "totalActualQty", "direction": "asc"}, limit=2)
    full = T.full(Planner, p, T.API)
    out = full["data"]
    check("(6) limit 2 asc = [01, 11] %r" % T.months(out), T.months(out) == ["2026-01", "2025-11"]
          and full.get("thang_khong_du_lieu") == ["2025-12"], full)
    that = {r.get("month"): (r.get("totalPlanQty"), r.get("totalActualQty")) for r in out}
    check("(6) dong that giu so", all(goc.get(m) == v for m, v in that.items()), that)
    # desc limit 1: data y het response_phase; thang trong van neu rieng o meta
    p = T.plan("month", "2025-10-01", "2026-01-31", order_by={"field": "totalActualQty", "direction": "desc"},
               limit=1)
    x = Planner(None, None, maa.ApiDataAdapter())
    r0 = x._response_phase([dict(d) for d in T.API], p)
    d0 = copy.deepcopy(r0["data"])
    r = x._fill_missing_periods(r0, p)
    check("(6) desc limit 1: data y het response_phase, meta 12", r["data"] == d0
          and r.get("thang_khong_du_lieu") == ["2025-12"], r)
    # Khoang toi tuong lai: khong dong 0 nao vao bang, meta khong co thang chua toi
    from app.dw import gio_vn
    nay = gio_vn.hom_nay().strftime("%Y-%m")
    for di in ("asc", "desc"):
        p = T.plan("month", "2025-10-01", "2027-12-31", order_by={"field": "totalActualQty", "direction": di},
                   limit=3)
        full = T.full(Planner, p, T.API)
        out = full["data"]
        check("(6) tuong lai %s: 3 thang that, khong dong 0 %r" % (di, T.months(out)),
              sorted(T.months(out)) == ["2025-10", "2025-11", "2026-01"]
              and not any(r.get("totalPlanQty") == 0 for r in out), out)
        m = full.get("thang_khong_du_lieu") or []
        check("(6) tuong lai %s: meta chi thang <= hien tai, co 12" % di, "2025-12" in m and all(t <= nay for t in m), m)
    # % dat: dong dien khong co % -> xuong cuoi, limit 2 khong lay
    p = T.plan("month", "2025-10-01", "2026-01-31",
               order_by={"field": "plan_attainment_percent", "direction": "asc"}, limit=2)
    out = T.full(Planner, p, T.API)["data"]
    check("(6) pct asc limit 2: khong co dong dien %r" % T.months(out), "2025-12" not in T.months(out)
          and len(out) == 2, out)
    # limit / order_by rac: khong vo, thang that khong bao gio ra 0, moi thang 1 dong
    co = {"2025-10", "2025-11", "2026-01"}
    for lim in ("2.5", "3", 3.5, True, False, 0, -1, None, "abc", "", float("inf"), [], {}):
        for ob in ({"field": "totalActualQty", "direction": "asc"}, {"field": "khong_co_cot"}, {"field": None},
                   "totalActualQty", None, {"field": "month", "direction": "desc"}, ["x"]):
            p = T.plan("month", "2025-10-01", "2026-01-31", order_by=ob, limit=lim)
            try:
                out = T.full(Planner, p, T.API)["data"]
            except Exception as e:  # noqa: BLE001
                check("(6) lim %r ob %r khong vo %r" % (lim, ob, e), False)
                continue
            zero = {r.get("month") for r in out if r.get("totalPlanQty") == 0}
            ms = T.months(out)
            check("(6) lim %r ob %r: thang that khong ra 0 %r" % (lim, ob, sorted(zero)), not (zero & co))
            check("(6) lim %r ob %r: moi thang 1 dong %r" % (lim, ob, ms), len(ms) == len(set(ms)))
            that = {r.get("month"): (r.get("totalPlanQty"), r.get("totalActualQty")) for r in out
                    if r.get("month") in co}
            check("(6) lim %r ob %r: so thang that giu" % (lim, ob), all(goc.get(m) == v for m, v in that.items()))
    # bang rong / dong khong dict / cot thieu: khong vo, khong bia dong
    p = T.plan("month", "2025-10-01", "2026-01-31", order_by={"field": "totalActualQty", "direction": "asc"}, limit=1)
    for rows in ([], [None, "rac"], [{"x": 1}]):
        try:
            out = T.full(Planner, p, rows)["data"]
            check("(6) bang %r: khong dien" % (rows,), not any(isinstance(r, dict) and r.get("month") for r in out),
                  out)
        except Exception as e:  # noqa: BLE001
            check("(6) bang %r khong vo %r" % (rows, e), False)
    # ngay hong / nam vo ly / khoang nguoc / thieu ky: khong vo, khong dien, so khong doi
    for frm, to in (("Invalid Date", "2026-01-31"), ("0000-01-01", "2026-01-31"), ("2025-10-01", "10000-01-01"),
                    ("2026-01-31", "2025-10-01"), (None, "2026-01-31"), ("", "")):
        p = T.plan("month", frm, to, order_by={"field": "totalActualQty", "direction": "asc"}, limit=1)
        try:
            x = Planner(None, None, maa.ApiDataAdapter())
            r0 = x._response_phase([dict(d) for d in T.API], p)
            r = x._fill_missing_periods(copy.deepcopy(r0), p)
            check("(6) ky %r..%r: y het response_phase" % (frm, to), r == r0, r)
        except Exception as e:  # noqa: BLE001
            check("(6) ky %r..%r khong vo %r" % (frm, to, e), False)
    p = T.plan("month", "2025-10-01", "2026-01-31", order_by={"field": "totalActualQty", "direction": "asc"}, limit=1)
    # goi thang _fill (khong qua _response_phase) -> luat cu: top-N khong dien
    x = Planner(None, None, maa.ApiDataAdapter())
    data = [{"month": "2025-10", "totalPlanQty": 1.0, "totalActualQty": 1.0}]
    r = x._fill_missing_periods({"data": copy.deepcopy(data), "count": 1}, p)
    check("(6) goi thang: giu luat cu", r["data"] == data, r)
    # bang truoc cat cua CAU TRUOC khong duoc dung cho cau sau (doi tuong data khac)
    x._response_phase([dict(d) for d in T.API], p)
    r = x._fill_missing_periods({"data": copy.deepcopy(data), "count": 1}, p)
    check("(6) bang truoc cat cua response khac -> khong dung", r["data"] == data, r)


# ---------------------------------------------------------------- (7)
def case_eval():
    import run_eval as R
    rows = [{"model": "A", "totalPlanQty": 100, "totalActualQty": 90, "plan_attainment_percent": 90.0},
            {"model": "B", "totalPlanQty": 300, "totalActualQty": 150, "plan_attainment_percent": 50.0}]
    spec = {"tu": "totalActualQty", "mau": "totalPlanQty"}

    def chk(text, rws=rows, sp=spec):
        resp = {"planner_result": {"data": rws}, "chat_text": text, "decision": {}}
        return R.Checker({"id": "x"}, resp).ty_le_gop(sp)

    # Σ/Σ = 240/400 = 60 %; trung binh cong % = 70 %
    check("(7) dung Σ/Σ 60%", chk("Tỷ lệ đạt chung 60% (240/400).") == [])
    check("(7) vi '60,0%'", chk("Tỷ lệ đạt chung 60,0 %") == [])
    check("(7) trung binh cong 70% -> SAI", chk("Tỷ lệ đạt trung bình 70%.") != [])
    check("(7) khong co so -> SAI", chk("Model A tốt hơn model B.") != [])
    e = chk("bất kỳ", rws=[])
    check("(7) 0 dong -> chua cham", e and all(x.startswith(R.UNSCORED_TAG) for x in e), e)
    check("(7) is_unscored", R.is_unscored({"ok": False, "errors": e}))
    e = chk("60%", rws=[{"model": "A", "totalPlanQty": 0, "totalActualQty": 5}])
    check("(7) mau 0 -> chua cham", e and e[0].startswith(R.UNSCORED_TAG), e)
    e = chk("60%", rws=[{"model": "A", "x": 1}])
    check("(7) thieu cot -> SAI (khong phai chua cham)", e and not e[0].startswith(R.UNSCORED_TAG), e)
    tong = rows + [{"model": "Tổng", "totalPlanQty": 400, "totalActualQty": 240}]
    check("(7) bo dong Tổng", chk("60%", rws=tong) == [])
    check("(7) chuoi / None trong cot", chk("60%", rws=rows + [{"model": "C", "totalPlanQty": None,
                                                                   "totalActualQty": "abc"}]) == [])
    lech = rows + [{"model": "D", "totalPlanQty": 100, "totalActualQty": None},
                   {"model": "E", "totalPlanQty": "abc", "totalActualQty": 50},
                   {"model": "F", "totalPlanQty": float("nan"), "totalActualQty": 50},
                   {"model": "G", "totalPlanQty": float("inf"), "totalActualQty": 50}]
    check("(7) tu/mau cung tap dong (thieu/rac/NaN/inf mot ben -> bo ca dong)", chk("60%", rws=lech) == [],
          chk("60%", rws=lech))
    check("(7) tolerance", chk("60.4%", sp=dict(spec, tolerance=0.5)) == [] and chk("60.4%") != [])
    check("(7) score_resp goi duoc ty_le_gop",
          R.score_resp({"id": "x", "expect": {"ty_le_gop": spec}},
                       {"planner_result": {"data": rows}, "chat_text": "60%", "decision": {}}) == [])
    cases, chains = R.load_suite(os.path.join(BACKEND, "tests", "eval", "cases_hoithoai.yaml"))
    h = [c for c in chains if c["id"] == "H437"]
    check("(7) H437 nap duoc, 3 luot", len(h) == 1 and len(h[0]["turns"]) == 3, h)
    if h:
        t1, t2, t3 = h[0]["turns"]
        check("(7) luot 2 chua cham", not t2.get("expect"))
        check("(7) luot 3 co ty_le_gop + group_by model",
              (t3.get("expect") or {}).get("ty_le_gop") == spec
              and (t3.get("expect") or {}).get("group_by_contains") == ["model"])
        for t in (t1, t3):
            for k in (t.get("expect") or {}):
                check("(7) %s: kiem tra %s co trong Checker" % (t["id"], k), callable(getattr(R.Checker, k, None)))


def main():
    for fn in (case_so_bang, case_num, case_prompt, case_sap, case_xep_hang, case_dien_thang, case_eval):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            check("%s nem loi %s: %s" % (fn.__name__, type(e).__name__, e), False)
    print("%s — %d loi / %d kiem" % ("DAT" if fails == 0 else "HONG", fails, total))
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
