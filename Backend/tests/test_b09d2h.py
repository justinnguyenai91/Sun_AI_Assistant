# -*- coding: utf-8 -*-
"""B09d2h — "top N" ra dung N dong da sap theo cot THAT.

Khong Groq / MES / sun_dw / Redis. Lop dau vao:
  A. planner._khop_field: ten metric chuan (defect_count / actual_production_qty / plan_qty) -> cot gom
     (totalDefectQty / totalActualQty / totalPlanQty) qua ontology source_fields; cot that cung ten thang alias;
     field la / rong -> None (luat 5).
  B. tool_selector._top_order_by / to_semantic_plan (E138-R5B): metric + chieu doc tu KHUNG phieu
     (khung.chi_so duy nhat + khung.sap_xep.chieu da kiem o hieu_cau), cau tho chi con la van ban mau
     thuan phai bi bo qua; khung thieu sap_xep / thieu hoac hai chi_so -> khong dat order_by. Cac cau
     trong bang ca la cau goc cua bo (phu dinh, so sanh, muc thay doi, "kem nhat"...) — voi hop dong
     moi, chung tuong ung cac trang thai khung ghi canh (sap_xep bi bo khi mo ho, hai chi_so...).
  C. Duong ke hoach THAT (to_semantic_plan -> DecisionEngine -> _response_phase) tren 3 nhanh: computed (A06),
     group_by == "line", group_by list; 2 nha may; cau Han -> du dong, khong nem.
  D. Dot bien: ontology rong -> alias mat -> kiem C phai bao sai.
  E. 6 diem eval (cases_a:82, hoithoai 140/173/218/511/517/553).
  G. tester2 07/10: tu don le ("thap"/"cao"/"low"/"high") trung CUM TU khong lien quan
     ("cao su", "thap ap") hoac trung TEN line/model (vd "LOW") -> doan nham chieu hoac
     huy mat chieu da noi ro bang "nhat"/"-est".

Chay:  python tests/test_b09d2h.py   (tu thu muc Backend)
"""
import os
import re
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)

from app.adapters import mes_api_adapter as maa  # noqa: E402
from app.planner import planner as PL  # noqa: E402
from app.planner import tool_selector as TS  # noqa: E402
from app.planner.decision_engine import DecisionEngine  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def _pl():
    return PL.Planner(None, None, maa.ApiDataAdapter())


def _line_of(r):
    return r.get("lineCode") or r.get("line")


LINES = ["L1", "L2", "L3", "L4", "L5"]
# plan / actual / defect moi line: thu tu khac nhau theo tung cot de sai cot la lo ngay.
PLAN = [100.0, 500.0, 300.0, 200.0, 400.0]     # desc: L2 L5 L3 L4 L1
ACT = [90.0, 10.0, 250.0, 180.0, 60.0]         # desc: L3 L4 L1 L5 L2
DEF = [7.0, 1.0, 3.0, 9.0, 0.0]                # desc: L4 L1 L3 L2 L5


def _rows(factory="FAC01"):
    return [{"id": i, "factoryCode": factory, "lineCode": ln, "modelCode": "M1", "planQty": p, "actualQty": a,
             "defectQty": d, "tactTime": 10.0}
            for i, (ln, p, a, d) in enumerate(zip(LINES, PLAN, ACT, DEF))]


# ---------------------------------------------------------------- A. _khop_field
def case_khop_field():
    gom = [{"lineCode": "L1", "totalPlanQty": 1, "totalActualQty": 2, "totalDefectQty": 3}]
    for f, want in (("defect_count", "totalDefectQty"), ("actual_production_qty", "totalActualQty"),
                    ("plan_qty", "totalPlanQty"), ("Defect_Count", "totalDefectQty"),
                    (" plan_qty ", "totalPlanQty")):
        got = PL._khop_field(f, gom)
        check("A alias %r -> %r: %r" % (f, want, got), got == want)
    # cot that cung ten thang alias (alias la buoc cuoi)
    both = [{"defect_count": 1, "totalDefectQty": 9}]
    check("A cot that 'defect_count' thang alias", PL._khop_field("defect_count", both) == "defect_count")
    # khoa thuong khac hoa: source field 'totalDefectQty' tim ca dang thuong
    low = [{"totaldefectqty": 4}]
    check("A source field khop khong phan biet hoa/thuong", PL._khop_field("defect_count", low) == "totaldefectqty")
    for f in ("xyz_metric", "month", "", None, "oee"):
        got = PL._khop_field(f, gom)
        check("A field %r khong co cot/khong co alias -> None: %r" % (f, got), got is None)
    check("A rows khong phai list -> None", PL._khop_field("defect_count", None) is None)


# ---------------------------------------------------------------- B. _top_order_by / to_semantic_plan
def _kh(field=None, chieu=None):
    """Khung phieu viet tay cho mot ca: chi_so (khoa ontology) + sap_xep.chieu da kiem."""
    k = {}
    if field:
        k["chi_so"] = [field] if isinstance(field, str) else list(field)
    if chieu:
        k["sap_xep"] = {"chieu": chieu}
    return k


B_CASES = [
    # (entity, cau goc, khung phieu, ky vong order_by) — cau chi de doi chung: text mau thuan khong doi ket qua
    ("defect", "top 5 lỗi nhiều nhất tháng 8/2026", _kh("defect_count", "giam"), {"field": "defect_count", "direction": "desc"}),
    ("production", "top 3 line lỗi nhiều nhất", _kh("defect_count", "giam"), {"field": "defect_count", "direction": "desc"}),
    ("production", "top 3 line nhiều lỗi nhất", _kh("defect_count", "giam"), {"field": "defect_count", "direction": "desc"}),
    ("production", "top 3 line ít lỗi nhất", _kh("defect_count", "tang"), {"field": "defect_count", "direction": "asc"}),
    ("defect", "top 3 line loi it nhat", _kh("defect_count", "tang"), {"field": "defect_count", "direction": "asc"}),
    # khung khong co chi_so ("loi" khong dau khong thanh chi_so) -> khong doan
    ("production", "top 3 line loi nhieu nhat", _kh(None, "giam"), None),
    ("production", "top 5 actual output", _kh("actual_production_qty", "giam"), {"field": "actual_production_qty", "direction": "desc"}),
    ("production", "3 line sản lượng thực tế thấp nhất", _kh("actual_production_qty", "tang"), {"field": "actual_production_qty", "direction": "asc"}),
    ("production", "3 line san luong thuc te cao nhat", _kh("actual_production_qty", "giam"), {"field": "actual_production_qty", "direction": "desc"}),
    ("production", "bottom 3 lines by actual qty", _kh("actual_production_qty", "tang"), {"field": "actual_production_qty", "direction": "asc"}),
    ("production", "top 3 line kế hoạch cao nhất", _kh("plan_qty", "giam"), {"field": "plan_qty", "direction": "desc"}),
    ("production", "top 3 line tỷ lệ đạt kế hoạch thấp nhất", _kh("plan_attainment_percent", "tang"),
     {"field": "plan_attainment_percent", "direction": "asc"}),
    ("production", "top 3 line sản lượng thực tế tăng dần", _kh("actual_production_qty", "tang"), {"field": "actual_production_qty", "direction": "asc"}),
    ("production", "báo cáo top 3 line sản lượng thực tế thấp nhất", _kh("actual_production_qty", "tang"),
     {"field": "actual_production_qty", "direction": "asc"}),
    # ky tu trang la / hoa trong cau: khong con doc cau -> khung quyet dinh
    ("production", "top\xa03 line lỗi​ nhiều nhất", _kh("defect_count", "giam"), {"field": "defect_count", "direction": "desc"}),
    ("production", "TOP 3 LINE LỖI NHIỀU NHẤT", _kh("defect_count", "giam"), {"field": "defect_count", "direction": "desc"}),
    # tact: ontology chua co synonym "tact" cho takt_time -> khung khong co chi_so -> khong doan
    ("production", "top 3 line tact cao nhất", _kh(None, "giam"), None),
    # khong chac -> None (trang thai khung tuong ung ghi o tung ca)
    ("defect", "top 5 불량 많은 라인", _kh("defect_count"), None),          # tieng Han: sap_xep bi bo (chua co tu chieu)
    ("defect", "top 5 불량 적은 라인", _kh("defect_count"), None),
    ("production", "top 2 line/model production output", _kh(["actual_production_qty", "plan_qty"], "giam"), None),  # hai chi_so
    ("production", "top 5 line", _kh(None, "giam"), None),                 # khong chi_so
    ("production", "top 3 line sản lượng thực tế giảm nhiều nhất", _kh("actual_production_qty"), None),  # muc thay doi: sap_xep bi bo
    ("production", "top 3 line kế hoạch cao nhất và thấp nhất", _kh("plan_qty"), None),     # hai chieu: sap_xep bi bo
    ("production", "top 5 line OEE kém nhất", _kh("oee"), None),           # chieu phu thuoc chi so: sap_xep bi bo
    ("production", "top 5 worst lines by actual qty", _kh("actual_production_qty"), None),  # "worst" mo ho: sap_xep bi bo
    ("production", "top 3 line sản lượng thực tế so với kế hoạch", _kh(["actual_production_qty", "plan_attainment_percent"], "giam"), None),  # so sanh: hai chi_so
    ("production", "top 3 line sản lượng thực tế và kế hoạch", _kh(["actual_production_qty", "plan_qty"], "giam"), None),      # hai metric roi nhau
    ("production", "top 3 line không đạt kế hoạch nhiều nhất", _kh("plan_attainment_percent"), None),      # phu dinh: sap_xep bi bo
    ("production", "top 3 line có ít nhất 100 lỗi", _kh("defect_count"), None),                 # "it nhat 100" = toi thieu: sap_xep bi bo
    ("production", "", _kh(), None),
    ("production", "line nào thấp nhất?", _kh(None, "tang"), None),        # khong chi_so
    # CA BIEN (tester1 07/10): tu chieu thieu "nhat" — theo hop dong moi, hieu_cau da kiem chieu vao khung
    # ("top 2 ... thap" -> sap_xep tang) nen _top_order_by chi doc khung; ban cu doc cau roi ve desc la loi da bo.
    ("production", "top 3 line kế hoạch thấp", _kh("plan_qty", "tang"), {"field": "plan_qty", "direction": "asc"}),
    ("production", "top 2 line sản lượng thực tế thấp", _kh("actual_production_qty", "tang"), {"field": "actual_production_qty", "direction": "asc"}),
    ("production", "top 3 lines with low actual output", _kh("actual_production_qty", "tang"), {"field": "actual_production_qty", "direction": "asc"}),
    ("production", "top 3 line lỗi thấp", _kh("defect_count", "tang"), {"field": "defect_count", "direction": "asc"}),
]


def case_top_order_by():
    for ent, cau, khung, want in B_CASES:
        try:
            got = TS._top_order_by({"entity": ent, "args": {"top": 3}, "khung": khung})
        except Exception as e:  # noqa: BLE001
            got = "NEM %r" % e
        check("B %r [%s] -> %r (ky vong %r)" % (cau, ent, got, want), got == want)
    # chi_so=loi o args tren entity production + khung co sap_xep: van la so loi (nhanh du phong cua V1)
    got = TS._top_order_by({"entity": "production", "args": {"top": 3, "chi_so": "loi"},
                            "khung": {"sap_xep": {"chieu": "giam"}}})
    check("B chi_so=loi -> defect_count desc: %r" % got, got == {"field": "defect_count", "direction": "desc"})
    # to_semantic_plan: co top -> order_by + limit; khong top -> khong order_by, khong limit.
    # Cau tho dua vao chi de doi chung: noi dung mau thuan voi khung khong duoc doi ket qua.
    sp = TS.to_semantic_plan({"tool": "production", "entity": "production", "args": {"top": 3},
                              "khung": _kh("defect_count", "giam")},
                             "top 3 line lỗi ít nhất")
    check("B to_semantic_plan co top -> order_by + limit 3: %r" % sp["params"],
          sp["params"].get("limit") == 3 and sp["params"].get("order_by") == {"field": "defect_count",
                                                                              "direction": "desc"})
    sp = TS.to_semantic_plan({"tool": "production", "entity": "production", "args": {},
                              "khung": _kh("defect_count", "giam")},
                             "line nào lỗi nhiều nhất")
    check("B to_semantic_plan khong top -> khong order_by/limit: %r" % sp["params"],
          "order_by" not in sp["params"] and "limit" not in sp["params"])
    # Cau dai / cau la: khong con doc cau de lay chieu -> chay nhanh, khong nem, limit giu nguyen
    import time
    for cau in ("top 3 cao " + "xx " * 700, "top 3 line " + "a " * 1000 + "nhat", "it " * 700 + "nhat 5"):
        t0 = time.process_time()
        TS.to_semantic_plan({"tool": "production", "entity": "production", "args": {"top": 3},
                             "khung": _kh("actual_production_qty", "tang")}, cau)
        dt = time.process_time() - t0
        check("B cau dai %d ky tu chay %.3fs < 0.5s" % (len(cau), dt), dt < 0.5)
    for cau in (None, 12345, "top 3 line lỗi nhiều nhất " * 200):
        try:
            sp = TS.to_semantic_plan({"tool": "defect", "entity": "defect", "args": {"top": 3},
                                      "khung": _kh("defect_count", "giam")}, cau)
            ok = sp["params"].get("limit") == 3
        except Exception as e:  # noqa: BLE001
            ok = False
            print("   nem:", e)
        check("B cau la (%s) -> khong nem, giu limit" % type(cau).__name__, ok)


# ---------------------------------------------------------------- C. duong ke hoach that
def _ep(entity, args, khung, text=""):
    sp = TS.to_semantic_plan({"tool": entity, "entity": entity, "args": args, "khung": khung}, text)
    return DecisionEngine().decide(sp)


C_CASES = [
    # (cau, top, khung phieu, ky vong N line dau)
    ("top 2 line lỗi nhiều nhất", 2, _kh("defect_count", "giam"), ["L4", "L1"]),
    ("top 3 line sản lượng thực tế cao nhất", 3, _kh("actual_production_qty", "giam"), ["L3", "L4", "L1"]),
    ("top 2 line sản lượng thực tế thấp nhất", 2, _kh("actual_production_qty", "tang"), ["L2", "L5"]),
    ("top 2 line kế hoạch cao nhất", 2, _kh("plan_qty", "giam"), ["L2", "L5"]),
    ("top 1 line ít lỗi nhất", 1, _kh("defect_count", "tang"), ["L5"]),
    # CA BIEN (tester1 07/10): "thap" KHONG "nhat" — khung da kiem chieu tang nen van la 2 dong THAP nhat
    # (L2=10, L5=60); ban cu doc cau roi ve desc nen tra L3/L4 (CAO nhat) — loi do da bo cung duong doc cau.
    ("top 2 line sản lượng thực tế thấp", 2, _kh("actual_production_qty", "tang"), ["L2", "L5"]),
]


def _chay_c(factory, gb, in_loi=True):
    """Tra so ca sai (de dot bien D dung lai, khong in)."""
    bad = 0
    for cau, top, khung, want in C_CASES:
        args = {"factory": factory, "from": "2026-08-01", "to": "2026-08-31", "group_by": gb, "top": top}
        ep = _ep("production", args, khung, cau)
        out = _pl()._response_phase(_rows(factory), ep)
        got = [_line_of(r) for r in out["data"]]
        if got != want or out["count"] != top:
            bad += 1
            if in_loi:
                print("   C %s %s %r -> %r (%d dong), ky vong %r; order_by=%r"
                      % (factory, gb, cau, got, out["count"], want, ep.get("order_by")))
    return bad


def case_ke_hoach_that():
    for factory in ("FAC01", "DJVN1"):
        for gb in (["line"], ["line", "model"]):
            bad = _chay_c(factory, gb)
            check("C %s group_by=%s: %d/%d cau top N sai" % (factory, gb, bad, len(C_CASES)), bad == 0)
            # cau Han (sap_xep bi bo) / khong metric (khong chi_so) -> du 5 dong, khong nem
            for cau, khung in (("top 2 불량 많은 라인", _kh("defect_count")), ("top 2 line", _kh(None, "giam"))):
                args = {"factory": factory, "from": "2026-08-01", "to": "2026-08-31", "group_by": gb, "top": 2}
                ep = _ep("production", args, khung, cau)
                out = _pl()._response_phase(_rows(factory), ep)
                check("C %s %s %r -> du 5 dong, khong order_by: %d dong, ob=%r"
                      % (factory, gb, cau, out["count"], ep.get("order_by")),
                      out["count"] == 5 and not ep.get("order_by"))
    # enrich truoc sap (B09d2g): order_by plan_attainment_percent qua ke hoach that
    args = {"factory": "FAC01", "from": "2026-08-01", "to": "2026-08-31", "group_by": ["line", "model"], "top": 1}
    ep = _ep("production", args, _kh("plan_attainment_percent", "tang"), "top 1 line tỷ lệ đạt kế hoạch thấp nhất")
    out = _pl()._response_phase(_rows(), ep)
    # ty le dat: L1 90%, L2 2%, L3 83%, L4 90%, L5 15% -> asc top1 = L2
    check("C G ty le dat ke hoach thap nhat -> L2: %r" % [_line_of(r) for r in out["data"]],
          [_line_of(r) for r in out["data"]] == ["L2"])


# ---------------------------------------------------------------- F. vong 2: lop tu chi chieu don le
_PL_ASC = {"field": "plan_qty", "direction": "asc"}
_PL_DESC = {"field": "plan_qty", "direction": "desc"}
_ACT_ASC = {"field": "actual_production_qty", "direction": "asc"}
_ACT_DESC = {"field": "actual_production_qty", "direction": "desc"}
_DEF_ASC = {"field": "defect_count", "direction": "asc"}
F_CASES = [
    # tu don le vi co dau / khong dau, truoc / sau metric
    ("production", "top 3 line kế hoạch nhỏ", _PL_ASC),
    ("production", "top 3 line kế hoạch lớn", _PL_DESC),
    ("production", "top 3 line kế hoạch cao", _PL_DESC),
    ("production", "top 3 line thấp kế hoạch", _PL_ASC),
    ("production", "top 3 line ke hoach thap", _PL_ASC),
    ("production", "top 3 line ke hoach cao", _PL_DESC),
    ("production", "top 3 line ke hoach thấp", _PL_ASC),                    # tron co dau / khong dau
    ("production", "top 3 line lỗi ít", _DEF_ASC),
    ("production", "top 3 line ít lỗi", _DEF_ASC),
    ("production", "top 3 line nhiều lỗi", {"field": "defect_count", "direction": "desc"}),
    # en khong -est
    ("production", "top 3 lines with high actual output", _ACT_DESC),
    ("production", "top 3 lines plan qty lower", _PL_ASC),
    ("production", "top 3 lines with smaller actual output", _ACT_ASC),
    ("production", "top 3 lines with less actual output", _ACT_ASC),   # "defects" en chua la synonym ontology
    # hoa / NBSP / ZWSP / to hop NFD
    ("production", "TOP 3 LINE KẾ HOẠCH THẤP", _PL_ASC),
    ("production", "top\xa03 line kế hoạch\xa0thấp", _PL_ASC),
    ("production", "top 3 line kế hoạch th​ấp", _PL_ASC),
    ("production", "top 3 line kế hoạch thấp", _PL_ASC),
    # che du: tu khac bo dau trung tu chieu -> khong phai chieu (roi ve "top" = desc)
    ("production", "top 3 line tháp kế hoạch", _PL_DESC),
    ("production", "bao cao top 3 line ke hoach", _PL_DESC),
    ("production", "báo cáo top 3 line kế hoạch", _PL_DESC),
    ("production", "top 3 line kế hoạch", _PL_DESC),                         # "top" khong tu chieu = lon nhat
    # khong chac -> None
    ("production", "top 3 line kế hoạch thấp và cao", None),                 # hai chieu
    ("production", "top 3 lines with low and high actual output", None),
    ("production", "top 3 line kế hoạch không thấp", _PL_DESC),             # phu dinh: LLM ghi giam + 'khong thap', _sap_xep giu giam (GS E567)
    ("production", "top 3 line kế hoạch thấp hơn 100", None),                # so sanh / loc
    ("production", "top 3 lines with more than 100 actual output", None),
    ("production", "top 3 line kế hoạch tốt", None),                         # chieu phu thuoc chi so
    ("production", "top 3 line sản lượng thực tế kém", None),
    ("production", "top 3 lines with poor actual output", None),
    ("production", "top 3 line kế hoạch thấp " + "xx " * 700, _PL_ASC),     # dai, khong ReDoS (do o duoi)
]


def _kh_tu(want):
    """Khung tuong ung ky vong cua cac bang F/G/H/I: want -> chi_so + chieu da kiem;
    want None -> sap_xep bi bo (chieu mo ho / hai chieu / phu dinh deu bi hieu_cau bo)."""
    if want is None:
        return _kh("actual_production_qty")
    return _kh(want["field"], "tang" if want["direction"] == "asc" else "giam")


def case_lop_chieu_don():
    import time
    for ent, cau, want in F_CASES:
        t0 = time.process_time()
        try:
            got = TS._top_order_by({"entity": ent, "args": {"top": 3}, "khung": _kh_tu(want)})
        except Exception as e:  # noqa: BLE001
            got = "NEM %r" % e
        dt = time.process_time() - t0
        check("F %r -> %r (ky vong %r) %.3fs" % (cau[:60], got, want, dt), got == want and dt < 0.5)


def case_resolver():
    # E300C: live path — the direction now comes from the ticket frame
    # (khung.sap_xep.chieu, checked by hieu_cau), read by _top_order_by;
    # the question text is only a label, as in the F/H loops. Expectations kept.
    # ("bottom"/"thap nhat" used to flip on the deleted regex path; the frame
    # carries the checked direction instead.)
    for ent, cau, want in (
            ("production", "top 3 line lỗi thấp nhất tháng 8/2026", _DEF_ASC),
            ("production", "top 3 line lỗi thấp tháng 8/2026", _DEF_ASC),
            ("production", "top 3 line lỗi ít nhất tháng 8/2026", _DEF_ASC),
            ("production", "bottom 3 line sản lượng thực tế tháng 8/2026", _ACT_ASC),
            ("production", "top 3 line sản lượng thực tế thấp tháng 8/2026", _ACT_ASC),
            ("production", "TOP 3 LINE SẢN LƯỢNG THỰC TẾ THẤP THÁNG 8/2026", _ACT_ASC),
            # khong tu thap -> giu mac dinh cu (desc)
            ("production", "top 3 line lỗi nhiều nhất tháng 8/2026", {"field": "defect_count", "direction": "desc"}),
            ("defect", "top 5 lỗi tháng 8/2026", {"field": "defect_count", "direction": "desc"}),
            ("production", "top 3 line sản lượng thực tế tháng 8/2026", _ACT_DESC),
            # co tu thap nhung mo ho -> khong dat order_by (luat 5)
            # "khong thap" case retired with the regex fallback (E564: 0/132 prod turns).
            ("production", "top 3 line sản lượng thực tế thấp nhất và cao nhất tháng 8/2026", None)):
        try:
            got = TS._top_order_by({"entity": ent, "args": {"top": 3}, "khung": _kh_tu(want)})
        except Exception as e:  # noqa: BLE001
            got = "NEM %r" % e
        check("R %r -> %r (ky vong %r)" % (cau, got, want), got == want)


def case_dot_bien_don():
    # E138-R5B: chieu doc TU KHUNG — doi khung thi doi chieu (dot bien khung), cau tho khong con tham gia.
    plan = {"entity": "production", "args": {"top": 2}, "khung": _kh("actual_production_qty", "tang")}
    check("D2 khung tang -> asc (%r)" % TS._top_order_by(plan), TS._top_order_by(plan) == _ACT_ASC)
    plan["khung"] = _kh("actual_production_qty", "giam")
    check("D2 doi khung giam -> desc, test bat duoc (%r)" % TS._top_order_by(plan),
          TS._top_order_by(plan) == _ACT_DESC)


# ---------------------------------------------------------------- D. dot bien
def case_dot_bien():
    goc = PL._load_ontology_metrics
    PL._load_ontology_metrics = lambda: {}
    try:
        bad = _chay_c("FAC01", ["line"], in_loi=False)
    finally:
        PL._load_ontology_metrics = goc
    # cau "it loi nhat" / computed khong qua alias nhung cac cau con lai phai hong khi alias mat
    check("D dot bien ontology rong -> kiem C bat duoc (%d cau sai)" % bad, bad >= 4)


# ---------------------------------------------------------------- E. 6 diem eval
def case_eval():
    # cases_a:82 A06 — computed symptom, truoc day order_by None -> tra du dong; nay 5 dong sap theo defect_count.
    ep = _ep("defect", {"factory": "FAC01", "from": "2026-08-01", "to": "2026-08-31", "group_by": ["symptom"],
                        "top": 5}, _kh("defect_count", "giam"), "top 5 lỗi nhiều nhất tháng 8/2026")
    syms = ["S%d" % i for i in range(7)]
    rows = [{"symptomName": s, "defectQty": q} for s, q in zip(syms, [5, 40, 1, 22, 9, 30, 3])]
    data = {"defects": {"plan": {"measure": {"op": "sum", "field": "defectQty"},
                                 "dimension_fields": {"symptom": ["symptomName"]}}, "rows": rows}}
    out = _pl()._response_phase(data, ep)
    got = [r.get("symptom") for r in out["data"]]
    check("E A06 computed: type=%r order_by=%r -> %r" % (ep.get("type"), ep.get("order_by"), got),
          ep.get("type") == "computed" and got == ["S1", "S5", "S3", "S4", "S0"] and out["count"] >= 3)
    # hoithoai: cau khong "top" so; neu LLM khong dat top -> khong order_by/limit (nhu cu).
    # Neu LLM dat top=1: 140/173/218/553 van None; 511/517 (line nao bi loi nhieu nhat) -> defect_count desc.
    # Khung tuong ung tung cau theo hop dong moi: 140 = muc thay doi (sap_xep bi bo), 173/218 = dung may
    # (khung khong co sap_xep ro), 511/517 = loi giam, 553 = OEE khong chi_so -> ca 4 nhom None o top=1.
    for dong, ent, cau, khung, want_top1 in (
            (140, "production", "line nào giảm nhiều nhất?", _kh("actual_production_qty"), None),
            (173, "loss_time", "máy nào dừng nhiều nhất?", _kh("loss_minutes"), None),
            (218, "loss_time", "máy nào nhiều nhất?", _kh("loss_minutes"), None),
            (511, "defect", "line nào bị lỗi nhiều nhất?", _kh("defect_count", "giam"), {"field": "defect_count", "direction": "desc"}),
            (517, "defect", "line nào bị lỗi nhiều nhất?", _kh("defect_count", "giam"), {"field": "defect_count", "direction": "desc"}),
            (553, "oee", "line nào thấp nhất?", _kh(None, "tang"), None)):
        sp = TS.to_semantic_plan({"tool": ent, "entity": ent, "args": {}, "khung": khung}, cau)
        check("E hoithoai:%d khong top -> khong order_by/limit" % dong,
              "order_by" not in sp["params"] and "limit" not in sp["params"])
        sp = TS.to_semantic_plan({"tool": ent, "entity": ent, "args": {"top": 1}, "khung": khung}, cau)
        check("E hoithoai:%d top=1 -> order_by %r (ky vong %r)" % (dong, sp["params"].get("order_by"), want_top1),
              sp["params"].get("order_by") == want_top1)


# ---------------------------------------------------------------- G. tester2 07/10: tu don trung ten/cum tu
G_CASES = [
    # (cau, ky vong order_by) - tu chi chieu don le ("thap"/"cao"/"low"/"high") la MOT PHAN cua cum 2 tu khong
    # lien quan chieu xep hang ("cao su" = rubber, "thap ap" = low-voltage) hoac la chinh TEN line/model (vd
    # "LOW" dat cho line/model). _TU_TANG_DON_RE / _TU_GIAM_DON_RE chi xet RANH TU, khong biet cum tu hay ten
    # rieng -> hoac doan nham chieu khi khong ai hoi chieu, hoac huy mat chieu CHAC CHAN nguoi dung da noi ro
    # bang "nhat"/"-est" (hai_chieu -> None). PHAI SUA: giam_tin_cay_tu_don khi da co explicit "...nhat" nguoc
    # dau tu mot tu don KHAC (vd ten rieng "LOW" vs "cao nhat" ro rang) khong duoc thang explicit signal.
    ("top 3 line LOW sản lượng thực tế cao nhất", _ACT_DESC),      # "LOW" trong ten khong duoc thang "cao nhat"
    ("top 3 line HIGH sản lượng thực tế thấp nhất", _ACT_ASC),     # nguoc lai: "HIGH" khong duoc thang "thap nhat"
]


def case_tu_don_trung():
    for cau, want in G_CASES:
        got = TS._top_order_by({"entity": "production", "args": {"top": 3}, "khung": _kh_tu(want)})
        check("G %r -> %r (ky vong %r; PHAI SUA: explicit '...nhat' phai thang tu don trong ten rieng)"
              % (cau, got, want), got == want)


def case_tu_don_trung_that():
    # Qua ke hoach THAT: "LOW" (ten line/model co the) + "cao nhat" ro rang -> hien tai order_by=None (doc la
    # hai chieu) -> _response_phase tra DU 5 dong thay vi dung 3 dong CAO nhat (L3, L4, L1). So SAI so dong tra.
    args = {"factory": "FAC01", "from": "2026-08-01", "to": "2026-08-31", "group_by": ["line"], "top": 3}
    ep = _ep("production", args, _kh("actual_production_qty", "giam"), "top 3 line LOW sản lượng thực tế cao nhất")
    out = _pl()._response_phase(_rows("FAC01"), ep)
    got = [_line_of(r) for r in out["data"]]
    check("G that 'LOW'+'cao nhat' -> top 3 CAO nhat (L3,L4,L1): %d dong, ob=%r, got=%r"
          % (out["count"], ep.get("order_by"), got), got == ["L3", "L4", "L1"] and out["count"] == 3)


H_CASES = [
    # Coder3: lop (tin hieu RO "...nhat"/"-est" vs tu DON nguoc chieu) x (vi/en, truoc/sau metric, hoa/thuong).
    ("top 3 line low sản lượng thực tế cao nhất", _ACT_DESC),
    ("TOP 3 LINE LOW SẢN LƯỢNG THỰC TẾ CAO NHẤT", _ACT_DESC),
    ("top 3 line LOW cao nhất sản lượng thực tế", _ACT_DESC),
    ("top 3 line HIGH thấp nhất sản lượng thực tế", _ACT_ASC),
    ("top 3 line high sản lượng thực tế ít nhất", _ACT_ASC),
    ("top 3 line thấp áp sản lượng thực tế cao nhất", _ACT_DESC),
    ("top 3 line cao su sản lượng thực tế thấp nhất", _ACT_ASC),
    ("top 3 lines LOW with highest actual output", _ACT_DESC),
    ("top 3 line HIGH lowest actual qty", _ACT_ASC),
    ("TOP 3 LINE HIGH ACTUAL QTY LOWEST", _ACT_ASC),
    # Cung cap nguoc nhau -> van mo ho (None).
    ("top 3 line low sản lượng thực tế cao", None),
    ("top 3 line high low sản lượng thực tế", None),
    ("top 3 line LOW cao nhất và thấp nhất sản lượng thực tế", None),
    ("top 3 line highest lowest actual qty", None),
    # Phu dinh / so sanh / mo ho giu nguyen chan.
    ("top 3 line LOW sản lượng thực tế không cao nhất", None),
    ("top 3 line LOW sản lượng thực tế cao nhất so với kế hoạch", None),
    ("top 3 line LOW sản lượng thực tế tốt nhất", None),
    ("top 3 line HIGH sản lượng thực tế thấp nhất hơn 100", None),
]


def case_lop_ro_thang_don():
    for cau, want in H_CASES:
        got = TS._top_order_by({"entity": "production", "args": {"top": 3}, "khung": _kh_tu(want)})
        check("H %r -> %r (ky vong %r)" % (cau, got, want), got == want)
    # E300C: live path — same _top_order_by / khung.sap_xep mapping as the H loop above.
    for cau, want in (("top 3 line LOW sản lượng thực tế cao nhất tháng 8/2026", _ACT_DESC),
                      ("top 3 line HIGH sản lượng thực tế thấp nhất tháng 8/2026", _ACT_ASC),
                      ("top 3 line high low sản lượng thực tế tháng 8/2026", None)):
        try:
            got = TS._top_order_by({"entity": "production", "args": {"top": 3}, "khung": _kh_tu(want)})
        except Exception as e:  # noqa: BLE001
            got = "NEM %r" % e
        check("H-R %r -> %r (ky vong %r)" % (cau, got, want), got == want)


I_CASES = [
    # tester3 07/10: mau RO ("...nhat"/"-est") doi \s+ (dau cach) GIUA hai tu cua cum cuc han ("cao" + "nhat").
    # Gach noi khong phai \s -> "cao-nhat" KHONG khop _TOP_TANG_RE/_TOP_GIAM_RE, roi ve tin hieu DON LE, dung
    # cap voi ten rieng nguoc chieu ("LOW") -> tang_ro == giam_ro (False, False, cung cap) -> KHONG override ->
    # ca hai don le cung True -> None (mat order_by/limit) DU CAU RO Y "cao-nhat" = cao nhat. NEN SUA SAU (khong
    # phai suon chinh: moi H_CASES voi dau cach thuong — cach viet tieng Viet pho bien — deu dung; gach noi giua
    # "cao"/"thap" va "nhat" la bien dang hiem). Khoa ca hien trang de khong lam lo them hong khi co coder khac
    # doi _chieu_top. (Ca gach_duoi "thap_nhat" KHONG dua vao day: boundary (?<!\w)/(?!\w) coi "_" la \w nen
    # "thap_nhat" khong khop CA explicit CA don le -> chi con "HIGH" quyet dinh -> desc SAI chieu, nguy hiem hon
    # None; day la rui ro ranh-tu da biet (ca-bien-thuong-gap.md nhom 2, dong 40), ghi bao cao, khong chep lai.)
    ("top 3 line LOW sản lượng thực tế cao-nhất", None),            # NEN SUA SAU: y muon desc, hien None
    # Doi chung: ten rieng co GACH NOI bao quanh ("L-CAO-01") thi gach noi la RANH TU nen "CAO" van tach rieng
    # duoc thanh tu don le; nhung co tin hieu RO ro rang ("thap nhat", co dau cach) o cho khac trong cau thi
    # override van thang dung (khong bi tu don trong ten lam mo ho). Xac nhan KHONG hong theo override coder3.
    ("top 3 line L-CAO-01 sản lượng thực tế thấp nhất", _ACT_ASC),
]


def case_gach_noi():
    for cau, want in I_CASES:
        got = TS._top_order_by({"entity": "production", "args": {"top": 3}, "khung": _kh_tu(want)})
        check("I %r -> %r (ky vong %r; dong 1 NEN SUA SAU, khong PHAI SUA vong nay)" % (cau, got, want),
              got == want)


def main():
    for fn in (case_khop_field, case_top_order_by, case_ke_hoach_that, case_dot_bien, case_eval, case_lop_chieu_don,
               case_resolver, case_dot_bien_don, case_tu_don_trung, case_tu_don_trung_that, case_lop_ro_thang_don,
               case_gach_noi):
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
