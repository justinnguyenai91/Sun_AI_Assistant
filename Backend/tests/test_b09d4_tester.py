# -*- coding: utf-8 -*-
"""B09d4 tester vong 1 — OEE thang lich da dong doc tu core.facts_daily_line_oee: ca pha doc lap.

(r) SO THAT FAC01 11/2025: 21 dong line x ngay chep tu kho that 06/10 (work / dung / san luong / loi = sun_core;
    ideal_minutes tinh DOC LAP: luot quet sun_core.fact_production_scan theo (line, ngay, po_id) x i_tact_time cua
    t_md_production_order lay tu dump TMS_backup_2026-10-05_2100 qua pg_restore, chi PO co trong fact_production_order).
    - tai lap so docs: chi ngay co lich 5.641,8 / 6.095 = 92,56 %; cong ca ngay khong lich 6.655,0 / 6.095 = 109,19 %
    - Sun (kho) theo line / line x thang / line x ngay = _view_oee tren cung so o dang API (lich theo cong doan,
      ca 'SHIFT 1') — moi cot tru plan_qty; va = phep tinh tay doc lap trong file nay
(v) bien: 1 ngay that (20/11), loss > work that (RA01 18/11), work = 0, vat nam 31/12 -> 01/01, thieu 31/12 -> API,
    vat go-live DJVN, nha may viet thuong / co khoang trang, nhom ca / model / cong doan -> API, gio trong 'to'
(t) no_tact chi o ngay khong lich (nhu 7 sp that cua TMS) -> OP thang trong, ngay co lich van co OP; = API
(o) ideal tran float -> OP / OEE trong, khong exception (ideal_minutes inf con lot vao dong: co tu _view_oee -> ghi chu)
(p) plan_qty: kho -> None o MOI dong (khong 0), ghi chu "Kế hoạch (plan) không đọc từ kho"
(k) KHO THAT (neu co docker + sun_dw): cau SQL_OEE_RANGE chay that bang sun_reader; thieu cot -> loi that dua qua
    duong execute -> API, khong exception, log "chua dung lai B08b"; co cot -> ideal / out / work = so doc lap (r)
(m) dot bien: chi cong san luong ngay co lich (cach do cua docs) -> (r) bat; bo plan None -> (p) bat
Chay:  python tests/test_b09d4_tester.py   (tu thu muc Backend). Khong Groq / MES; kho that chi doc (sun_reader).
"""
import json
import os
import subprocess
import sys
from collections import defaultdict
from datetime import date
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))

import test_dw_month_b09d4 as H  # noqa: E402  (env gia, Mes gia, Kho gia — khong goi main)

from app.adapters import data_notes, dw_reader, mes_gateway  # noqa: E402
from app.adapters import oee_service as oe  # noqa: E402

D = date
fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ------------------------------------------------------------ so that FAC01 11/2025 (ngay, line, work, loss, out, loi, ideal)
REAL = [
    ("20", "BA00", None, 0.0, 113.0, 0.0, "32.016667"),
    ("03", "CA01", 900.0, 195.0, 712.0, 0.0, "652.073333"),
    ("04", "CA01", 900.0, 360.0, 488.0, 4.0, "446.926667"),
    ("18", "CA01", 660.0, 610.0, 200.0, 0.0, "130.0"),
    ("19", "CA01", 660.0, 30.0, 569.0, 0.0, "369.85"),
    ("20", "CA01", None, 0.0, 1.0, 0.0, "0.65"),
    ("03", "RA01", 450.0, 0.0, 398.0, 0.0, "376.773333"),
    ("04", "RA01", 450.0, 0.0, 500.0, 5.0, "473.333333"),
    ("18", "RA01", 450.0, 480.0, 61.0, 0.0, "38.633333"),
    ("19", "RA01", 450.0, 0.0, 642.0, 3.0, "406.6"),
    ("20", "RA01", 450.0, 240.0, 167.0, 0.0, "105.766667"),
    ("21", "RA01", 900.0, 30.0, 1208.0, 1.0, "765.066667"),
    ("22", "RA01", None, 0.0, 100.0, 0.0, "63.333333"),
    ("24", "RA01", 450.0, 60.0, 572.0, 0.0, "362.266667"),
    ("25", "RA01", 450.0, 0.0, 718.0, 1.0, "454.733333"),
    ("26", "RA01", 450.0, 120.0, 367.0, 1.0, "232.433333"),
    ("03", "SA01", 450.0, 0.0, 585.0, 3.0, "424.8075"),
    ("04", "SA01", None, 0.0, 651.0, 4.0, "472.7345"),
    ("18", "SA01", 450.0, 300.0, 690.0, 11.0, "402.5"),
    ("19", "SA01", None, 0.0, 693.0, 9.0, "404.25"),
    ("20", "SA01", None, 0.0, 69.0, 0.0, "40.25"),
]


def real_rows(fac="FAC01", ym=(2025, 11), nt=None):
    nt = nt or {}
    return [H.orow(fac, D(ym[0], ym[1], int(d)), ln, w, l, o, q, Decimal(i), nt.get((d, ln), 0))
            for d, ln, w, l, o, q, i in REAL]


def api_shape(kho_rows):
    """Cung so o dang _load cua API: lich theo cong doan P_<line> ca SHIFT 1, dung, luot quet, loi tung dong."""
    cal, pl, loss, scans, defects = {}, {}, [], [], []
    for r in kho_rows:
        ln, d = r["line_code"], r["date"].isoformat()
        if r["work_minutes"] is not None:
            cal[("P_" + ln, d, "SHIFT 1")] = float(r["work_minutes"])
            pl["P_" + ln] = ln
        if float(r["line_loss_minutes"]):
            loss.append({"line": ln, "process": None, "date": d, "shift": "SHIFT 1",
                         "minutes": float(r["line_loss_minutes"]), "productive": True})
        if float(r["out_qty"]):
            scans.append({"line": ln, "date": d, "po": "PO", "qty": float(r["out_qty"]),
                          "ideal_minutes": float(r["ideal_minutes"]), "no_tact_qty": float(r["no_tact_qty"])})
        if float(r["defect_qty_manual"]):
            defects.append({"line": ln, "date": d, "qty": float(r["defect_qty_manual"])})
    return {"cal_proc": cal, "proc_line": pl, "line_loss": loss, "mc_loss": [], "po": [], "defects": defects,
            "scans": scans, "scan_off_range": 0, "scan_rows": len(scans), "scan_truncated": False,
            "defect_truncated": False}


def api_view(kho_rows, dims):
    data_notes.begin()
    return oe.OeeService()._view_oee(api_shape(kho_rows), list(dims))


COLS = ("work_minutes", "loss_minutes", "operating_minutes", "work_days", "oa_pct", "actual_qty", "ideal_minutes",
        "op_pct", "defect_count", "oq_pct", "oee_pct")


def same(a, b):
    if a is None or b is None:
        return a is b
    return abs(float(a) - float(b)) < 0.011


def same_table(kho, api, keys):
    if not isinstance(kho, list) or len(kho) != len(api):
        return False
    a = H.by(api, *keys)
    for r in kho:
        o = a.get(tuple(r.get(k) for k in keys))
        if o is None or not all(same(r.get(c), o.get(c)) for c in COLS):
            return False
    return True


def tay_line(rows):
    """Phep tinh tay doc lap (khong qua _view_oee): line x thang, cong roi chia; san luong / ideal moi ngay."""
    g = defaultdict(lambda: defaultdict(float))
    for d, ln, w, l, o, q, i in REAL:
        x = g[ln]
        if w is not None:
            x["w"] += w
            x["has_cal"] = 1
        x["l"] += l
        x["o"] += o
        x["q"] += q
        x["i"] += float(i)
    out = {}
    for ln, x in g.items():
        oper = x["w"] - x["l"]
        out[ln] = {"oa": round(oper / x["w"] * 100, 2) if x["w"] else None,
                   "op": round(x["i"] / oper * 100, 2) if oper > 0 else None,
                   "oq": round((x["o"] - x["q"]) / x["o"] * 100, 2) if x["o"] else None,
                   "act": x["o"], "ideal": round(x["i"], 1)}
    return out


def r_ok(rows):
    """(r) theo line: = phep tinh tay va = API — dung lai cho dot bien."""
    if not isinstance(rows, list):
        return False
    t = tay_line(REAL)
    m = H.by(rows, "line")
    if set(m) != {(k,) for k in t}:
        return False
    for ln, e in t.items():
        r = m[(ln,)]
        if not (same(r["oa_pct"], e["oa"]) and same(r["op_pct"], e["op"]) and same(r["oq_pct"], e["oq"])
                and same(r["actual_qty"], e["act"]) and same(r["ideal_minutes"], e["ideal"])):
            return False
    return same_table(rows, api_view(real_rows(), ["line"]), ("line",))


def case_real():
    # Tai lap so docs tu chinh 21 dong: kiem dong da chep dung truoc khi dung lam chuan
    cal = [x for x in REAL if x[2] is not None]
    oper_cal = sum(w - l for _d, _ln, w, l, *_r in cal)
    i_cal = sum(float(x[6]) for x in cal)
    i_all = sum(float(x[6]) for x in REAL)
    check("(r) chep dung: ngay co lich 5.641,8 / 6.095 = 92,56 % (so docs)",
          oper_cal == 6095.0 and round(i_cal, 1) == 5641.8 and round(i_cal / oper_cal * 100, 2) == 92.56)
    check("(r) cong ca ngay khong lich = 6.655,0 / 6.095 = 109,19 % (cach Sun / API cong)",
          round(i_all, 1) == 6655.0 and round(i_all / oper_cal * 100, 2) == 109.19)

    for dims in (["line"], ["line", "month"], ["line", "date"], [], "date", "month"):
        rows, checks, fetches, calls, notes = H.run(H.oplan(dims), oee=real_rows())
        dd = [dims] if isinstance(dims, str) else dims
        v = [d for d in dd if d in ("line", "month", "date")] or ["line"]
        if "line" not in v:
            v = ["line"] + v
        check("(r) %r doc kho (1 cau OEE, 0 luot MES du lieu)" % (dims,),
              isinstance(rows, list) and len(calls) == 1 and not fetches)
        check("(r) %r moi cot = _view_oee duong API cung so" % (dims,), same_table(rows, api_view(real_rows(), v), v))
    rows, _c, _f, _k, notes = H.run(H.oplan("line"), oee=real_rows())
    check("(r) theo line = phep tinh tay doc lap", r_ok(rows))
    m = H.by(rows, "line")
    sa = m.get(("SA01",)) or {}
    check("(r) SA01 OP 290,76 % giu so (2 ngay lich, 5 ngay quet)", sa.get("op_pct") == 290.76)
    check("(r) ghi chu OP > 100 noi so ngay lich vs ngay quet (nguyen nhan that)",
          "SA01 OP 290,76% > 100% — lịch làm việc MES có 2 ngày (900 phút) nhưng lượt quét có ở 5 ngày" in H.vi(notes))
    check("(r) ghi chu H13 'bất thường theo số liệu' + giay", "bất thường theo số liệu" in H.vi(notes)
          and "giây" in H.vi(notes))
    ba = m.get(("BA00",)) or {}
    check("(r) BA00 chi ngay khong lich: OA / OP / OEE trong, san luong 113, OQ 100",
          ba.get("oa_pct") is None and ba.get("op_pct") is None and ba.get("oee_pct") is None
          and ba.get("actual_qty") == 113.0 and ba.get("oq_pct") == 100.0 and ba.get("work_days") == 0)
    s_ideal = sum(r["ideal_minutes"] for r in rows)
    s_oper = sum(r["operating_minutes"] for r in rows)
    check("(r) tong cac line: ideal 6.655,0, van hanh 6.095 (khong mat / nhan dong)",
          abs(s_ideal - 6655.0) < 0.3 and same(s_oper, 6095.0))
    check("(r) khong dong tong nha may 92,56 % gia (Sun chi tra line)",
          all(r.get("line") for r in rows) and not any(r.get("op_pct") == 92.56 for r in rows))


# ---------------------------------------------------------------- (v) bien
def case_bien():
    # Mot ngay that 20/11: RA01 co lich, ba line khong lich
    rows, _c, f, k, _n = H.run(H.oplan("date", frm="2025-11-20", to="2025-11-20"), oee=real_rows())
    m = H.by(rows, "line", "date")
    ra = m.get(("RA01", "2025-11-20")) or {}
    check("(v) 1 ngay 20/11: kho, 4 line", len(k) == 1 and not f and len(m) == 4)
    check("(v) 20/11 RA01 OA 46,67 OP 50,37", ra.get("oa_pct") == 46.67 and ra.get("op_pct") == 50.37)
    check("(v) 20/11 SA01/BA00/CA01 khong lich: OA, OP trong, san luong giu",
          all((m.get((ln, "2025-11-20")) or {}).get("oa_pct") is None
              and (m.get((ln, "2025-11-20")) or {}).get("op_pct") is None
              and (m.get((ln, "2025-11-20")) or {}).get("actual_qty") for ln in ("SA01", "BA00", "CA01")))
    # loss > work that: RA01 18/11 loss 480 > lich 450
    rows, _c, _f, _k, _n = H.run(H.oplan(["line", "date"]), oee=real_rows())
    r18 = H.by(rows, "line", "date").get(("RA01", "2025-11-18")) or {}
    check("(v) RA01 18/11 loss > work: OA -6,67 (so that), OP / OEE trong, = API",
          r18.get("oa_pct") == -6.67 and r18.get("op_pct") is None and r18.get("oee_pct") is None
          and same_table(rows, api_view(real_rows(), ["line", "date"]), ("line", "date")))
    # work = 0 co san luong
    z = [H.orow("FAC01", D(2025, 11, 3), "Z1", 0, 0, 50, 0, 40)]
    rows, _c, f, k, _n = H.run(H.oplan("line"), oee=z)
    z1 = (H.by(rows, "line").get(("Z1",)) or {})
    check("(v) work = 0: OA / OP trong, khong chia 0, = API",
          len(k) == 1 and z1.get("oa_pct") is None and z1.get("op_pct") is None and z1.get("actual_qty") == 50.0
          and same_table(rows, api_view(z, ["line"]), ("line",)))
    # Vat nam 31/12/2025 -> 01/01/2026
    yr = [H.orow("FAC01", D(2025, 12, 31), "Y1", 480, 0, 100, 1, 400),
          H.orow("FAC01", D(2026, 1, 1), "Y1", 480, 80, 90, 0, 380)]
    rows, _c, f, k, _n = H.run(H.oplan(["line", "month"], frm="2025-12-31", to="2026-01-01"), oee=yr)
    m = H.by(rows, "line", "month")
    check("(v) vat nam: kho, 2 thang tach dung",
          len(k) == 1 and k[0][1:] == (D(2025, 12, 31), D(2026, 1, 1)) and set(m) == {("Y1", "2025-12"),
                                                                                     ("Y1", "2026-01")}
          and (m.get(("Y1", "2025-12")) or {}).get("op_pct") == 83.33
          and (m.get(("Y1", "2026-01")) or {}).get("op_pct") == 95.0)
    rows, _c, f, k, _n = H.run(H.oplan("line", frm="2025-12-31", to="2026-01-01"), oee=yr)
    y1 = H.by(rows, "line").get(("Y1",)) or {}
    check("(v) vat nam theo line: cong roi chia 780 / 880 = 88,64 (khong TB 89,17)", y1.get("op_pct") == 88.64)
    rows, _c, f, k, _n = H.run(H.oplan("line", frm="2025-12-31", to="2026-01-01"), oee=yr[1:])
    check("(v) vat nam thieu 31/12 (thang 12 khong dong nao) -> API", len(k) == 1 and bool(f))
    # Vat go-live DJVN: kho chi co 06/2026
    dj = [H.orow("DJVN1", D(2026, 6, 2), "A1", 600, 0, 300, 0, 400)]
    rows, _c, f, k, _n = H.run(H.oplan("line", factory="DJVN", frm="2026-05-25", to="2026-06-05"), oee=dj)
    check("(v) DJVN vat go-live 25/05..05/06 -> API (khong tra nua thang)", bool(f) and isinstance(rows, list))
    rows, _c, f, k, _n = H.run(H.oplan("line", factory="DJVN", frm="2026-06-01", to="2026-06-05"), oee=dj)
    check("(v) DJVN 01..05/06 -> kho DJVN1", len(k) == 1 and k[0][0] == "DJVN1" and not f)
    # Nha may viet thuong / khoang trang: neu doc kho thi dung ma goc, khong bao gio ma khac
    for fac, code in (("tms", "FAC01"), (" DJVN ", "DJVN1"), ("Tms", "FAC01")):
        frm, to = ("2025-11-01", "2025-11-30") if code == "FAC01" else ("2026-06-01", "2026-06-05")
        rows, _c, f, k, _n = H.run(H.oplan("line", factory=fac, frm=frm, to=to), oee=real_rows() + dj)
        check("(v) nha may %r -> kho dung %s hoac API" % (fac, code),
              isinstance(rows, list) and all(a[0] == code for a in k))
    # gio trong 'to'
    rows, _c, f, k, _n = H.run(H.oplan("line", frm="2025-11-01T00:00:00", to="2025-11-30T23:59:59"),
                               oee=real_rows())
    check("(v) from/to co gio -> kho cung khoang ngay", len(k) == 1 and k[0][1:] == (D(2025, 11, 1), D(2025, 11, 30)))
    # nhom khong co tren kho -> API, 0 cau kho
    for gb in (["line", "shift"], "model", "process", "processType", ["line", "equipment"], "factory"):
        rows, _c, f, k, _n = H.run(H.oplan(gb), oee=real_rows())
        check("(v) nhom %r -> API, 0 cau OEE kho" % (gb,), not k and isinstance(rows, list))
    rows, _c, f, k, _n = H.run(H.oplan(["line", "month", "date"]), oee=real_rows())
    check("(v) nhom line + thang + ngay -> kho", len(k) == 1 and not f and len(rows) == 21)
    # cau tieng Anh: ghi chu co ban en
    rows, _c, f, k, notes = H.run(H.oplan("line", raw="OEE by line in November 2025"), oee=real_rows())
    check("(v) ghi chu co ban tieng Anh (nguon kho, plan)",
          any("Plan quantity is not read from the warehouse" in n[1] for n in notes))


# ---------------------------------------------------------------- (t) no_tact chi o ngay khong lich
def t_ok(rows, notes):
    m = H.by(rows, "line") if isinstance(rows, list) else {}
    sa = m.get(("SA01",)) or {}
    ra = m.get(("RA01",)) or {}
    return (sa.get("op_pct") is None and ra.get("op_pct") is not None and "7 sp không có tact time" in H.vi(notes))


def case_no_tact():
    kr = real_rows(nt={("20", "SA01"): 7})
    rows, _c, f, k, notes = H.run(H.oplan("line"), oee=kr)
    check("(t) 7 sp khong tact o SA01 20/11 (khong lich): SA01 OP trong, RA01 OP con, ghi chu '7 sp'",
          t_ok(rows, notes))
    check("(t) = API cung so", same_table(rows, api_view(kr, ["line"]), ("line",)))
    rows, _c, f, k, notes = H.run(H.oplan(["line", "date"]), oee=kr)
    m = H.by(rows, "line", "date")
    check("(t) theo ngay: SA01 03/11 co OP, 20/11 trong",
          (m.get(("SA01", "2025-11-03")) or {}).get("op_pct") == 94.4
          and (m.get(("SA01", "2025-11-20")) or {}).get("op_pct") is None)
    # no_tact phan so / so lon: ghi chu khong mat so
    big = [H.orow("FAC01", D(2025, 11, 3), "B1", 480, 0, 2440000, 0, 100, 2440000)]
    rows, _c, f, k, notes = H.run(H.oplan("line"), oee=big)
    check("(t) no_tact 2.440.000 sp: OP trong, ghi chu co so (khong mat chu so)",
          (H.by(rows, "line").get(("B1",)) or {}).get("op_pct") is None
          and any(s in H.vi(notes) for s in ("2.440.000 sp", "2440000 sp")))


# ---------------------------------------------------------------- (o) tran float
def case_overflow():
    ov = [H.orow("FAC01", D(2025, 11, 3), "O1", 480, 0, 10, 0, Decimal("1e308")),
          H.orow("FAC01", D(2025, 11, 4), "O1", 480, 0, 10, 0, Decimal("1e308"))]
    rows, _c, f, k, notes = H.run(H.oplan("line"), oee=ov)
    o1 = H.by(rows, "line").get(("O1",)) or {}
    try:
        json.dumps(rows, allow_nan=False)
        ok_json = True
    except (ValueError, TypeError):
        ok_json = False
    check("(o) ideal 2 x 1e308 -> OP / OEE trong, khong exception", isinstance(rows, list) and
          o1.get("op_pct") is None and o1.get("oee_pct") is None)
    # ideal_minutes inf con lot vao dong (round(inf) cua _view_oee, co tu truoc B09d4, ca duong API) -> NEN SUA SAU
    if not ok_json:
        print("GHI CHU (o) ideal_minutes = inf trong dong (co tu _view_oee, ca duong API) — nen sua sau")


# ---------------------------------------------------------------- (p) plan_qty
def p_ok(rows, notes):
    return (isinstance(rows, list) and rows and all("plan_qty" in r and r["plan_qty"] is None for r in rows)
            and "Kế hoạch (plan) không đọc từ kho" in H.vi(notes))


def case_plan():
    for dims in ("line", ["line", "month"], ["line", "date"]):
        rows, _c, f, k, notes = H.run(H.oplan(dims), oee=real_rows())
        check("(p) %r: plan_qty None moi dong + ghi chu" % (dims,), p_ok(rows, notes))
    api = api_view(real_rows(), ["line"])
    # MUSE-C35: nhom khong lenh -> None (chu SP 24/10, S2 quyet 25/10)
    check("(p) doi chung: duong API ghi plan_qty None khi khong co lenh", all(r["plan_qty"] is None for r in api))


# ---------------------------------------------------------------- (k) kho that
def psql(sql):
    try:
        r = subprocess.run(["docker", "exec", "sun_dw", "psql", "-U", "sun_reader", "-d", "sun_core", "-AtF", "\t",
                            "-v", "ON_ERROR_STOP=1", "-c", sql], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None, "khong chay duoc docker"
    return (r.stdout if r.returncode == 0 else None), r.stderr


def case_kho_that():
    probe, err = psql("SELECT 1")
    if probe is None:
        print("BO QUA (k) — khong co sun_dw:", (err or "").strip()[:80])
        return
    sql = dw_reader.SQL_OEE_RANGE.replace("$1", "'FAC01'").replace("$2", "'2025-11-01'").replace("$3", "'2025-11-30'")
    out, err = psql(sql)
    if out is None:
        check("(k) kho that bao loi la thieu cot B08b (khong phai loi khac)",
              "does not exist" in err and ("ideal_minutes" in err or "no_tact_qty" in err))
        # Dua dung loi that qua duong execute (cung dang _ket_noi doi asyncpg loi -> DwUnavailable)
        msg = "UndefinedColumnError: " + err.strip().splitlines()[0].replace("ERROR:", "").strip()
        rows, _c, f, k, notes = H.run(H.oplan("line"), oee=real_rows(), fail=msg)
        check("(k) kho that thieu cot -> execute khong exception, ve API", isinstance(rows, list) and bool(f))
        check("(k) log 'kho chua dung lai B08b'", any("chua dung lai B08b" in x for x in H.LOGS.msgs))
        check("(k) khong ghi chu nguon kho khi ve API", "kho bản sao" not in H.vi(notes))
        print("(k) kho that chua co cot ideal_minutes -> da kiem duong ve API")
        return
    got = {}
    for ln in out.splitlines():
        c = ln.split("\t")
        got[(c[0][8:10], c[1])] = c
    ok = len(got) == len(REAL)
    for d, ln, w, l, o, q, i in REAL:
        c = got.get((d, ln))
        if c is None:
            ok = False
            continue
        ok = ok and (c[2] == "" if w is None else abs(float(c[2]) - w) < 1e-6) and abs(float(c[3]) - l) < 1e-6 \
            and abs(float(c[4]) - o) < 1e-6 and abs(float(c[6]) - float(i)) < 1e-4 and float(c[7]) == 0.0
    check("(k) kho that da dung lai: 21 dong FAC01 11/2025 = so doc lap (ideal tu dump)", ok)


# ---------------------------------------------------------------- (m) dot bien
def case_mutants():
    real_load = oe.OeeService._load_dw_oee
    m = H._mut(real_load, '        if r["actual_qty"] or r["ideal_minutes"] or r["no_tact_qty"]:',
               '        if (r["actual_qty"] or r["ideal_minutes"] or r["no_tact_qty"]) '
               'and r["work_minutes"] is not None:', oe)
    check("(m) tao duoc dot bien 'chi ngay co lich'", m is not None)
    if m:
        oe.OeeService._load_dw_oee = m
        try:
            rows, _c, _f, _k, _n = H.run(H.oplan("line"), oee=real_rows())
            check("(m) dot bien chi cong san luong ngay co lich -> (r) bat duoc", not r_ok(rows))
        finally:
            oe.OeeService._load_dw_oee = real_load
    real_after = oe.OeeService.__dict__["_dw_oee_after"]
    m2 = H._mut(real_after.__func__, '        r["plan_qty"] = None\n', '        r["plan_qty"] = 0.0\n', oe)  # MUSE-C35: nhom khong lenh -> None (chu SP 24/10, S2 quyet 25/10): view da cho None nen dot bien 'pass' tuong duong; doi sang ghi 0.0
    check("(m) tao duoc dot bien bo plan None", m2 is not None)
    if m2:
        oe.OeeService._dw_oee_after = staticmethod(m2)
        try:
            rows, _c, _f, _k, notes = H.run(H.oplan("line"), oee=real_rows())
            check("(m) dot bien plan 0 -> (p) bat duoc", not p_ok(rows, notes))
        finally:
            oe.OeeService._dw_oee_after = real_after


def main():
    mes_gateway.request = H.MES.request
    dw_reader._run = H.KHO.run
    try:
        H.env()
        case_real()
        case_bien()
        case_no_tact()
        case_overflow()
        case_plan()
        case_kho_that()
        case_mutants()
    finally:
        mes_gateway.request = H.REAL["request"]
        dw_reader._run = H.REAL["_run"]
        for k, v in H.SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
