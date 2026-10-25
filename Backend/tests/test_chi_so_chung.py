# -*- coding: utf-8 -*-
"""B65-1 luot 1 — chi so chung (app/planner/chi_so.py): MOT bang dong qua moi duong ra CUNG mot so.

  A. so(): chuoi "95,5" / "95%" / "1.234.567" / ZWSP / NBSP / dau tru unicode; "1.234" = 1.234 (float cu).
  B. ty_le / ty_le_dat / ty_le_loi / yield_ / ppm / oa / op / oq / oee: None, NaN, inf, am, mau 0, chuoi rac
     -> khong nem loi, khong doan.
  C. Cung mot bang (san luong, loi, OEE co cot phut) qua chi_so, enrich_rows, chi_ra_top.tra_loi,
     oee_service._view_oee (du lieu gia), _summarize_by_line (cot tong), cong thuc ontology (_safe_eval_formula).
  D. gop (H42 b): Σtu ÷ Σmau, KHAC trung binh cong %; bang chi co cot % -> "khong gop" kem ly do.
  E. oee_service B53c2(1) so tren so da tron, B53c2(2) OEE > 100 do loss am -> ghi chu neu dung nguyen nhan.
  F. ontology H40: "hieu suat" -> oee / performance_rate; efficiency_rate da xoa; performance_rate khong formula.
  G. Grep gac: phep chia ty le (x 100) trong app/ ngoai chi_so chi con o bang GIU (moi cho ghi ly do).

0 luot MES / Groq. Chay: python tests/test_chi_so_chung.py (tu Backend).
"""
import io
import math
import os
import re
import sys
from decimal import Decimal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import chi_so as C  # noqa: E402

fails = 0
n_ca = 0


def check(name, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


# ------------------------------------------------------------------ A. so()
SO = [
    (95, 95.0), (95.5, 95.5), (0, 0.0), (-3, -3.0), ("95", 95.0), ("95,5", 95.5), ("95.5", 95.5),
    ("95%", 95.0), ("95,5%", 95.5), (" 95,5 % ".replace(" %", "%"), 95.5), ("​95,5", 95.5),
    ("95 ", 95.0), ("﻿12", 12.0), ("− 5".replace(" ", ""), -5.0), ("-5", -5.0), ("+5", 5.0),
    ("1.234.567", 1234567.0), ("1.234,5", 1234.5), ("1,234,567", 1234567.0), ("1,234.5", 1234.5),
    ("0,125", 0.125), ("0.125", 0.125), ("1234.567", 1234.567), ("12,5", 12.5),
    # sua sau luot 1: mot dau cham khong phay = float() nhu cu (API MES theo kieu EN); chi phay = thap phan VN
    ("1.234", 1.234), ("-1.234", -1.234), ("1,234", 1234.0), ("0.5", 0.5), (".5", 0.5), ("5.", 5.0),
    ("1e5", 100000.0), ("1.5E-3", 0.0015), ("-1,234,567", -1234567.0), ("1.234.567,89", 1234567.89),
    ("1,234,567.89", 1234567.89), ("12.345,6%", 12345.6),
    # khong chac -> None: nhom nghin lech 3 so, dau thap phan lap, sau cung khong phai chu so
    ("1.23.4", None), ("1,23,4", None), ("1.234,5,6", None), ("1,234.5.6", None), ("12,34.5", None),
    ("1.234,", None), (",5", None), ("1,", None), ("1234.567,5", None),
    # rac
    (None, None), ("", None), ("   ", None), ("%", None), ("-", None), ("abc", None),
    ("nan", None), ("inf", None), ("1.2.3", None), ("1,2,3", None), ("12..5", None), (True, None),
    (False, None), (float("nan"), None), (float("inf"), None), (-float("inf"), None), ([1], None),
    ({"a": 1}, None), (Decimal("2.5"), 2.5), (Decimal("NaN"), None), (10 ** 400, None),
]
for v, want in SO:
    try:
        got = C.so(v)
    except Exception as e:  # noqa: BLE001
        got = "LOI %r" % e
    check("A so(%r) -> %r" % (v, want), got == want, got)

# A2. Moi chuoi so kieu EN ma float() (duong cu 12273de) doc duoc -> so() ra DUNG so do (khong doi so duong dung)
for s_en in ("0", "1", "-1", "+2", "1.234", "1234.5", "0.001", "-0.5", ".25", "7.", "1e5", "1E-2", "-2.5e3",
             "95.5", "100.004", "130", " 42.0 ", "00012.50", "1_000"):
    try:
        cu = float(s_en)
    except ValueError:
        cu = None
    check("A2 so(%r) == float() cu %r" % (s_en, cu), C.so(s_en) == cu, C.so(s_en))

# ------------------------------------------------------------------ B. ham ty le, dau vao rac
check("B ty_le 190/200", C.ty_le(190, 200) == 95.0, C.ty_le(190, 200))
check("B ty_le chuoi '190' / '200,0'", C.ty_le("190", "200,0") == 95.0)
for tu, mau in ((1, 0), (1, -5), (1, None), (None, 5), (float("nan"), 5), (5, float("nan")), (float("inf"), 5),
                (5, float("inf")), ("abc", 5), (5, "1.23.4"), (1e308, 1e-308)):
    try:
        got = C.ty_le(tu, mau)
    except Exception as e:  # noqa: BLE001
        got = "LOI %r" % e
    check("B ty_le(%r, %r) -> None" % (tu, mau), got is None, got)
check("B ty_le tu am van ra so (am la du lieu, khong giau)", C.ty_le(-40, 100) == -40.0)
check("B ty_le_dat lam tron 2", C.ty_le_dat(1, 3) == 33.33, C.ty_le_dat(1, 3))
check("B ty_le_loi 19/190", C.ty_le_loi(19, 190) == 10.0)
check("B ty_le_loi mau 0", C.ty_le_loi(5, 0) is None)
check("B yield_ 190, 19", C.yield_(190, 19) == 90.0)
check("B yield_ None", C.yield_(None, 1) is None and C.yield_(10, None) is None)
check("B ppm 3/1000", C.ppm(3, 1000) == 3000.0, C.ppm(3, 1000))
check("B ppm mau 0", C.ppm(3, 0) is None)
check("B oa 450/90", C.oa(450, 90) == 80.0, C.oa(450, 90))
check("B oa w 0 / w am (van ra so, luat 5) / None", C.oa(0, 0) is None and C.oa(-10, 0) == 100.0 and C.oa(None, 1) is None)
check("B op oper 0", C.op(100, 0) is None)
check("B oq 0 san luong", C.oq(0, 0) is None)
check("B oee thieu thanh phan -> None (khong gia dinh 100)", C.oee(80, None, 99) is None)
check("B oee 80*90*95/10000", abs(C.oee(80, 90, 95) - 68.4) < 1e-9, C.oee(80, 90, 95))
check("B oee tran -> None", C.oee(1e200, 1e200, 1e200) is None)
check("B oee_trung_binh_may", C.oee_trung_binh_may([60, 70, "80,5"]) == 70.17, C.oee_trung_binh_may([60, 70, "80,5"]))
check("B oee_trung_binh_may rac -> None", C.oee_trung_binh_may([60, "x"]) is None
      and C.oee_trung_binh_may([]) is None and C.oee_trung_binh_may(None) is None and C.oee_trung_binh_may(5) is None)

# ------------------------------------------------------------------ C. mot bang qua moi duong
from app.planner.metrics_insights import MetricsComputer  # noqa: E402
from app.planner.planner import _safe_eval_formula, _load_ontology_metrics  # noqa: E402
from app.ai import chi_ra_top as CRT  # noqa: E402
from app.ai.synthesis import _summarize_by_line  # noqa: E402

BANG = [  # hai line, moi line hai ngay — so le de trung binh cong % khac Σ/Σ
    {"lineCode": "L1", "date": "2026-08-01", "totalPlanQty": 200, "totalActualQty": 190, "totalDefectQty": 19},
    {"lineCode": "L1", "date": "2026-08-02", "totalPlanQty": 1000, "totalActualQty": 500, "totalDefectQty": 5},
    {"lineCode": "L2", "date": "2026-08-01", "totalPlanQty": 300, "totalActualQty": 330, "totalDefectQty": 0},
    {"lineCode": "L2", "date": "2026-08-02", "totalPlanQty": 7, "totalActualQty": 3, "totalDefectQty": 1},
]
ONT = _load_ontology_metrics()


def f_ont(metric, r):
    v = _safe_eval_formula(ONT[metric]["formula"], {
        "actual_production_qty": r["totalActualQty"], "plan_qty": r["totalPlanQty"],
        "defect_count": r["totalDefectQty"], "good_qty": r["totalActualQty"] - r["totalDefectQty"]})
    return None if v is None else round(v, 2)


enr = MetricsComputer.enrich_rows([dict(r) for r in BANG])
for r, e in zip(BANG, enr):
    a, p, d = r["totalActualQty"], r["totalPlanQty"], r["totalDefectQty"]
    for cot, ham, ont, g in (("plan_attainment_percent", C.ty_le_dat(a, p), "plan_attainment_percent", "plan_attainment"),
                             ("defect_percent", C.ty_le_loi(d, a), "defect_percent", "defect"),
                             ("yield_percent", C.yield_(a, d), "yield_rate", "yield")):
        vals = {"chi_so": ham, "enrich": e.get(cot), "ontology": f_ont(ont, r),
                "gop 1 dong": C.gop([r], g)["gia_tri"]}
        check("C %s %s/%s cung so qua moi duong" % (cot, r["lineCode"], r["date"]),
              len(set(vals.values())) == 1 and ham is not None, vals)

# enrich: chuoi rac KHONG doc thanh 0 (truoc B65-1 nem loi -> None); chuoi VN doc dung; ten truoc hong roi ten sau
for row, want in (
        ({"totalPlanQty": 100, "totalActualQty": "abc"}, (None, None, None)),
        ({"totalPlanQty": 100, "totalActualQty": 0, "actualQty": "x"}, (None, None, None)),
        ({"totalPlanQty": 100, "totalActualQty": 90, "totalDefectQty": "loi"}, (90.0, None, None)),
        ({"totalPlanQty": "1.000,0", "totalActualQty": "950", "totalDefectQty": "9,5"}, (95.0, 1.0, 99.0)),
        ({"totalPlanQty": 100, "totalActualQty": float("nan"), "actualQty": 80}, (80.0, None, None)),  # MUSE-C36: thieu -> None (chu SP 24/10)
        ({"totalPlanQty": 100}, (None, None, None)),  # MUSE-C36: thieu -> None (chu SP 24/10)
        ({"totalPlanQty": 100, "totalActualQty": -40}, (-40.0, None, None)),
        ({"totalPlanQty": Decimal("200"), "totalActualQty": Decimal("190"), "totalDefectQty": Decimal("19")},
         (95.0, 10.0, 90.0)),
        ({"totalPlanQty": 10 ** 400, "totalActualQty": 5}, (None, None, None))):  # MUSE-C36: thieu -> None (chu SP 24/10)
    try:
        e = MetricsComputer.enrich_rows([dict(row)])[0]
        got = (e.get("plan_attainment_percent"), e.get("defect_percent"), e.get("yield_percent"))
    except Exception as ex:  # noqa: BLE001
        got = "LOI %r" % ex
    check("C enrich %r -> %r" % (row, want), got == want, got)
gt = C.gop([{"totalActualQty": float("nan"), "actualQty": 80, "totalPlanQty": 100}], "plan_attainment")
check("C gop: ten truoc NaN roi qua ten sau hop le", gt["gop"] and gt["gia_tri"] == 80.0, gt)

# chi_ra_top gop theo line (Σ thuc te / Σ ke hoach) == chi_so.gop tren cac dong cua line
for loc, vi in (("vi", True), ("en", False)):
    for order, ln in (("desc", "L2"), ("asc", "L1")):
        ra = []
        txt = CRT.tra_loi({"kind": "line", "order": order, "metric": "dat_ke_hoach"}, [dict(r) for r in BANG],
                          locale=loc, _ra=ra)
        g = C.gop([r for r in BANG if r["lineCode"] == ln], "plan_attainment")
        pct = CRT._fmt(g["gia_tri"], vi, 2) + "%"
        check("C chi_ra_top %s %s %s = gop %s" % (loc, order, ln, pct),
              txt and pct in txt and ra == [ln] and g["gop"], (txt, ra, g))

# _summarize_by_line: cot tong = Σ tu / Σ mau cua gop
sm = {r["lineCode"]: r for r in _summarize_by_line([dict(r) for r in BANG])}
for ln in ("L1", "L2"):
    g = C.gop([r for r in BANG if r["lineCode"] == ln], "plan_attainment")
    check("C _summarize_by_line %s tong = Σtu/Σmau cua gop" % ln,
          sm[ln].get("totalActualQty__tong") == g["tu"] and sm[ln].get("totalPlanQty__tong") == g["mau"], (sm[ln], g))

# ------------------------------------------------------------------ D. gop H42 b
g = C.gop(BANG, "plan_attainment")
tb = sum(C.ty_le_dat(r["totalActualQty"], r["totalPlanQty"]) for r in BANG) / len(BANG)
check("D gop = Σ/Σ (1023/1507)", g["gop"] and g["gia_tri"] == round(1023 / 1507 * 100, 2) and g["tu"] == 1023
      and g["mau"] == 1507 and g["cach_gop_ma"] == C.TI_SO and g["ly_do_ma"] == [], g)
check("D gop KHAC trung binh cong %", round(tb, 2) != g["gia_tri"], (tb, g))
check("D gop alias plan_attainment_percent", C.gop(BANG, "plan_attainment_percent")["gia_tri"] == g["gia_tri"])
check("D gop loi Σloi/Σsl", C.gop(BANG, "defect")["gia_tri"] == round(25 / 1023 * 100, 2), C.gop(BANG, "defect"))
check("D gop yield", C.gop(BANG, "yield")["gia_tri"] == round(998 / 1023 * 100, 2), C.gop(BANG, "yield"))
# Cot dang chuoi VN van gop duoc
gs = C.gop([{"planQty": "1.000,0", "actualQty": "950"}, {"planQty": "500", "actualQty": "1.234.567"}], "plan_attainment")
check("D gop cot chuoi", gs["gop"] and gs["mau"] == 1500.0 and gs["tu"] == 1235517.0, gs)
# Khong gop
for ten, rows, co in (
        ("chi co cot %", [{"line": "L1", "oee_pct": 50}, {"line": "L2", "oee_pct": 70}], "oee"),
        ("chi co cot % ty le dat", [{"plan_attainment_percent": 90}, {"plan_attainment_percent": 80}], "plan_attainment"),
        ("thieu mau mot dong", [{"totalActualQty": 5, "totalPlanQty": 10}, {"totalActualQty": 5}], "plan_attainment"),
        ("mau chuoi khong chac", [{"totalActualQty": 5, "totalPlanQty": "1.23.4"}], "plan_attainment"),
        ("mau am", [{"totalActualQty": 5, "totalPlanQty": 10}, {"totalActualQty": 5, "totalPlanQty": -3}], "plan_attainment"),
        ("tu am", [{"totalActualQty": -5, "totalPlanQty": 10}], "plan_attainment"),
        ("Σmau 0", [{"totalActualQty": 0, "totalPlanQty": 0}], "plan_attainment"),
        ("NaN", [{"totalActualQty": float("nan"), "totalPlanQty": 10}], "plan_attainment"),
        ("inf", [{"totalActualQty": 1, "totalPlanQty": float("inf")}], "plan_attainment"),
        ("tran tong", [{"totalActualQty": 1, "totalPlanQty": 1.7e308}, {"totalActualQty": 1, "totalPlanQty": 1.7e308}],
         "plan_attainment"),
        ("rong", [], "plan_attainment"), ("None", None, "plan_attainment"), ("khong phai list", 5, "plan_attainment"),
        ("dong rac", ["x", 3, None], "oee"), ("chi so la", [{"a": 1}], "abc"), ("chi so None", [{"a": 1}], None),
        ("OEE theo ca (actual None)", [{"work_minutes": 450, "loss_minutes": 0, "operating_minutes": 450,
                                        "ideal_minutes": None, "actual_qty": None, "defect_count": None}], "oee")):
    try:
        r = C.gop(rows, co)
    except Exception as e:  # noqa: BLE001
        r = {"gop": "LOI %r" % e}
    check("D khong gop: %s" % ten, r.get("gop") is False and r.get("gia_tri") is None and r.get("ly_do_ma")
          and r.get("cach_gop_ma") == C.KHONG_GOP, r)
r = C.gop([{"line": "L1", "oee_pct": 50}, {"line": "L2", "oee_pct": 70}], "oee")
check("D chi cot OEE %: ly do noi khong lay trung binh", "không lấy trung bình" in __import__("app.ai.khung_tra_loi", fromlist=["x"]).ly_do_gop(r["ly_do_ma"], "vi"), r)

# ------------------------------------------------------------------ C/D OEE: oee_service._view_oee (du lieu gia)
from app.adapters import data_notes  # noqa: E402
from app.adapters.oee_service import OeeService  # noqa: E402


def du_lieu(loss_l1=(30, 60), defect_l1=(2, 0)):
    """Hai line x hai ngay; phut nguyen de round(.,1) tren dong khong lech."""
    cal, pl, loss, scans, po, de = {}, {}, [], [], [], []
    for ln, w, qty, tact_min, plan, dl, dq in (("L1", (480, 600), (300, 420), 1.0, (320, 400), loss_l1, defect_l1),
                                               ("L2", (450, 500), (100, 390), 1.0, (200, 400), (0, 20), (5, 7))):
        pc = ln + "-P9"
        pl[pc] = ln
        for i, day in enumerate(("2026-08-01", "2026-08-02")):
            cal[(pc, day, "SHIFT 1")] = w[i]
            loss.append({"line": ln, "date": day, "shift": "SHIFT 1", "minutes": dl[i], "productive": True})
            scans.append({"line": ln, "date": day, "po": "", "qty": qty[i], "ideal_minutes": qty[i] * tact_min,
                          "no_tact_qty": 0.0})
            po.append({"line": ln, "date": day, "plan": plan[i]})
            de.append({"line": ln, "date": day, "qty": dq[i]})
    return {"cal_proc": cal, "proc_line": pl, "line_loss": loss, "scans": scans, "po": po, "defects": de,
            "scan_rows": len(scans), "scan_truncated": False, "defect_truncated": False}


def view(data, dims):
    data_notes.begin()
    rows = OeeService()._view_oee(data, list(dims))
    return rows, data_notes.snapshot()


theo_ngay, _ = view(du_lieu(), ("line", "date"))
theo_thang, _ = view(du_lieu(), ("line", "month"))
check("C OEE: 4 dong ngay, 2 dong thang", len(theo_ngay) == 4 and len(theo_thang) == 2, (theo_ngay, theo_thang))
for r in theo_ngay:
    w, l, im, a, d = r["work_minutes"], r["loss_minutes"], r["ideal_minutes"], r["actual_qty"], r["defect_count"]
    oa, op_, oq = C.oa(w, l), C.op(im, w - l), C.oq(a, d)
    vals = {"view": (r["oa_pct"], r["op_pct"], r["oq_pct"], r["oee_pct"]),
            "chi_so": tuple(round(x, 2) for x in (oa, op_, oq, C.oee(oa, op_, oq))),
            "gop 1 dong": tuple(C.gop([r], k)["gia_tri"] for k in ("oa", "op", "oq", "oee"))}
    check("C OEE 1 dong %s/%s cung so" % (r["line"], r["date"]), len(set(vals.values())) == 1, vals)
for r in theo_thang:
    g = C.gop([x for x in theo_ngay if x["line"] == r["line"]], "oee")
    tp = g.get("thanh_phan", {})
    got = (tp.get("oa", {}).get("gia_tri"), tp.get("op", {}).get("gia_tri"), tp.get("oq", {}).get("gia_tri"),
           g["gia_tri"])
    want = (r["oa_pct"], r["op_pct"], r["oq_pct"], r["oee_pct"])
    check("C OEE gop 2 ngay %s (Σ phut) = view theo thang" % r["line"], got == want and g["gop"], (got, want))
    tb = sum(x["oee_pct"] for x in theo_ngay if x["line"] == r["line"]) / 2
    check("C OEE gop %s khac trung binh cong OEE ngay" % r["line"], round(tb, 2) != g["gia_tri"], (tb, g))
# availability cua _view_loss_line cung so voi chi_so.oa
ll = OeeService()._view_loss_line(du_lieu(), ["line"])
for r in ll:
    check("C loss_line availability %s = chi_so.oa" % r["line"],
          r["availability_pct"] == round(C.oa(r["work_minutes"], r["loss_minutes"]), 2), r)

# ------------------------------------------------------------------ E. B53c2(1)(2)


def vo_ly(snap):
    return [(vi, en) for vi, en in snap["notes"] if vi.startswith("Số vô lý")]


# (2) loss am L1 ngay 1 -> OA > 100, OP <= 100 -> OEE > 100: neu dung nguyen nhan, khong noi "lich lam viec"
d = du_lieu(loss_l1=(-100, 60))
d["scans"][0]["qty"] = d["scans"][0]["ideal_minutes"] = 100  # OP L1 ngay 1 = 100/580 < 100
d["defects"][0]["qty"] = 0
rows, snap = view(d, ("line", "date"))
r1 = [r for r in rows if r["line"] == "L1" and r["date"] == "2026-08-01"][0]
ov = vo_ly(snap)
check("E2 OA > 100 do loss am, OEE > 100, OP <= 100", r1["oa_pct"] > 100 and r1["op_pct"] <= 100
      and r1["oee_pct"] is not None, r1)
# B65-1 vong sua (luat 5): OEE <= 100 van co ghi chu vi OA > 100 tinh tu phut dung am — dung nguyen nhan
check("E2 (OEE %s) ghi chu" % r1["oee_pct"], bool(ov) and (r1["oee_pct"] > 100 or (
      "OA 120,83%" in ov[0][0] and "tổng phút dừng âm" in ov[0][0] and "lịch làm việc MES" not in ov[0][0])),
      (r1, snap["notes"]))
if r1["oee_pct"] <= 100:
    # chinh lai de OEE vuot: OP ~ 99
    d["scans"][0]["qty"] = d["scans"][0]["ideal_minutes"] = 574
    rows, snap = view(d, ("line", "date"))
    r1 = [r for r in rows if r["line"] == "L1" and r["date"] == "2026-08-01"][0]
    ov = vo_ly(snap)
check("E2 OEE vuot that", r1["oee_pct"] > 100 and r1["op_pct"] <= 100, r1)
vi, en = ov[0] if ov else ("", "")
check("E2 ghi chu neu OEE va nguyen nhan loss am", "L1 / 2026-08-01 OEE" in vi and "vì tổng phút dừng âm (-100 phút)" in vi
      and ("OA %s%%" % ("%.2f" % r1["oa_pct"]).replace(".", ",")) in vi, vi)
check("E2 khong bao kiem tra lich lam viec", "lịch làm việc" not in vi and vi.endswith("kiểm tra dữ liệu dừng máy."), vi)
check("E2 ban en", "because total stop minutes are negative (-100 min)" in en and en.endswith("check the stop-time data."), en)
# tron hai nguyen nhan: them L2 OP > 100 do lich -> loi dan neu ca hai
d["scans"][2]["qty"] = d["scans"][2]["ideal_minutes"] = 900
rows, snap = view(d, ("line", "date"))
ov = vo_ly(snap)
check("E2 hai nguyen nhan -> loi dan ca hai", ov and ov[0][0].endswith("kiểm tra lịch làm việc và dữ liệu dừng máy.")
      and ov[0][1].endswith("check the work calendar and the stop-time data."), ov)
# OQ > 100 do loi am
d = du_lieu(defect_l1=(-50, 0))
d["scans"][0]["qty"] = d["scans"][0]["ideal_minutes"] = 440
rows, snap = view(d, ("line", "date"))
r1 = [r for r in rows if r["line"] == "L1" and r["date"] == "2026-08-01"][0]
ov = vo_ly(snap)
if r1["oee_pct"] is not None and r1["oee_pct"] > 100 and r1["op_pct"] <= 100:
    check("E2 OQ > 100 do loi am", ov and "vì số lỗi âm (-50)" in ov[0][0] and ov[0][0].endswith("kiểm tra dữ liệu lỗi."), ov)
else:
    check("E2 OQ > 100: khong vuot thi khong ghi chu", not ov, (r1, ov))
# (1) OP 100,004 -> dong 100.0 -> khong ghi chu; 100,006 -> 100.01 -> co ghi chu
for qty, co in ((450.018, False), (450.027, True)):
    d = du_lieu(loss_l1=(30, 60))
    d["cal_proc"][("L1-P9", "2026-08-01", "SHIFT 1")] = 480
    d["scans"][0]["qty"] = d["scans"][0]["ideal_minutes"] = qty
    rows, snap = view(d, ("line", "date"))
    r1 = [r for r in rows if r["line"] == "L1" and r["date"] == "2026-08-01"][0]
    check("E1 OP %r -> ghi chu %s" % (r1["op_pct"], co), bool(vo_ly(snap)) == co, (r1, snap["notes"]))

# ------------------------------------------------------------------ F. ontology H40
from app.planner.domain_registry import DomainRegistry  # noqa: E402

reg = DomainRegistry()
check("F 'hiệu suất' -> entity oee", reg.priority_entity("line nào hiệu suất thấp nhất") == "oee")
check("F 'hieu suat' khong dau -> entity oee", reg.priority_entity("hieu suat line CA01 thang 8") == "oee")
check("F 'hiệu suất' -> metric performance_rate", reg.parse_metrics("hiệu suất tháng 8") == ["performance_rate"],
      reg.parse_metrics("hiệu suất tháng 8"))
check("F efficiency_rate da xoa", "efficiency_rate" not in ONT)
check("F performance_rate khong con formula actual/plan", "formula" not in ONT.get("performance_rate", {})
      and "depends_on" not in ONT.get("performance_rate", {}), ONT.get("performance_rate"))
check("F 'tỷ lệ đạt' van la ty le dat", "plan_attainment_percent" in (reg.parse_metrics("tỷ lệ đạt kế hoạch") or []),
      reg.parse_metrics("tỷ lệ đạt kế hoạch"))

# ------------------------------------------------------------------ G. grep gac phep chia ty le
APP = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app"))
_PCT = re.compile(r"\*\s*100(?:\.0*)?(?![\d._])|(?<![\w.])100(?:\.0*)?\s*\*|\*\s*1_?000_?000\b|/\s*10000\b")
# (file tuong doi trong app/, doan ma) -> ly do. Cho nao het dung thi xoa dong o day (dong thua cung la SAI).
GIU = {
    ("adapters/views_service.py", "round(actual / plan * 100, 1)"): "bang tien do views (B65-9 chuyen sang tang 5)",
    ("adapters/views_service.py", "round(ng / lot * 100, 3)"): "ty le NG views (B65-9)",
    ("adapters/wh_service.py", "round(ba / bp * 100, 2)"): "fulfillment kho ban sao (B65-9)",
    ("adapters/wh_service.py", "round(bn / bq * 100, 3)"): "ng_rate kho ban sao (B65-9)",
    ("adapters/wh_service.py", "round(len(passed) / len(judged) * 100, 2)"): "pass_rate IQC kho (B65-9)",
    ("adapters/wh_service.py", "round(len(done) / len(g) * 100, 2)"): "done_rate PM kho (B65-9)",
    ("adapters/wh_service.py", "round(len(on_time) / len(done) * 100, 2)"): "on_time PM kho (B65-9)",
    ("admin_api.py", "/ cheapest[\"cost_period\"] - 1) * 100"): "chi phi LLM trang admin, khong phai chi so SX",
    ("admin_api.py", "round(100.0 * down / (up + down), 1)"): "ty le phan hoi thumbs-down trang admin, khong phai chi so SX",
    ("ai/kiem_so.py", "tap.append(abs(f) * 100)"): "B65-2 tang 7: so 0..1 cua nguon doi sang % de DOI CHIEU cau tra "
                                                   "loi, khong tinh chi so nao",
}
# Ca file: chi_so (chinh no), hoi_sau / tra_kho* (SQL mau cua tra kho, giu nguyen theo ke hoach B65-1)
BO_QUA_FILE = ("planner/chi_so.py", "adapters/hoi_sau_service.py")
gap = {}
la = []
for goc, _, files in os.walk(APP):
    rel_goc = os.path.relpath(goc, APP)
    if rel_goc == "dw" or rel_goc.startswith("dw" + os.sep) or "__pycache__" in rel_goc:
        continue
    for f in files:
        if not f.endswith(".py"):
            continue
        rel = os.path.normpath(os.path.join(rel_goc, f)).replace(os.sep, "/")
        if rel in BO_QUA_FILE or os.path.basename(rel).startswith("tra_kho"):
            continue
        with open(os.path.join(goc, f), encoding="utf-8") as fh:
            for i, dong in enumerate(fh, 1):
                code = dong.split("#", 1)[0]
                if not _PCT.search(code):
                    continue
                khoa = next((k for k in GIU if k[0] == rel and k[1] in dong), None)
                if khoa:
                    gap[khoa] = gap.get(khoa, 0) + 1
                else:
                    la.append("%s:%d: %s" % (rel, i, dong.strip()[:120]))
check("G 0 phep chia ty le ngoai chi_so / bang GIU", not la, la)
thua = [k for k in GIU if k not in gap]
check("G bang GIU khong co dong thua (cho da sua thi xoa khoi GIU)", not thua, thua)
# Tu kiem regex: bat dung cac dang chia, khong bat so 100 tron / 1000
for s, co in (("x / y * 100", True), ("100.0 * a / b", True), ("(a/b)*100", True), ("a * 100.0", True),
              ("v * 1000000", True), ("a*b*c/10000", True), ("limit = 100", False), ("x * 1000", False),
              ("[:100]", False), ("x * 100_000", False), ("1.100 * 2", False)):
    check("G regex %r -> %s" % (s, co), bool(_PCT.search(s)) == co)

print("%d/%d ca dung" % (n_ca - fails, n_ca))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
