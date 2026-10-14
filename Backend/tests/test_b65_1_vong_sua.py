# -*- coding: utf-8 -*-
"""B65-1 vong sua sau tester — khong Groq / MES / sun_dw.

  (1) MOT luat doc chuoi so: chi_so.so == so_bang == synthesis._num == enrich_rows == _sap_theo == nhan_dinh
      cho cung bang chuoi ("1,000" = 1000 o MOI duong; truoc day so() doc 1.0 -> enrich ra 50000%).
  (2) Luat 5: OA / OQ tinh tu lich / phut dung / san luong AM van hien so + ghi chu "Số vô lý"; nhan dinh gan
      "bất thường" (mau am); mau 0 -> None. Dau vao rac khong nem loi.
  (3) B09d2dv: kiem tai test_b65_1_luot3 (6) — o day chi kiem dong 0 khong vao xep hang nhan dinh.

Chay:  python tests/test_b65_1_vong_sua.py   (tu thu muc Backend)
"""
import math
import os
import sys
from decimal import Decimal

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)

from app.adapters import data_notes  # noqa: E402
from app.adapters.oee_service import OeeService  # noqa: E402
from app.ai import nhan_dinh as N  # noqa: E402
from app.ai import synthesis  # noqa: E402
from app.planner import chi_so as C  # noqa: E402
from app.planner.metrics_insights import MetricsComputer  # noqa: E402
from app.planner.planner import _sap_theo  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


# ---------------------------------------------------------------- (1)
BANG = (
    ("1,000", 1000.0), ("1,234", 1234.0), ("1,200", 1200.0), ("-1,234", -1234.0), ("+1,234", 1234.0),
    ("1,234%", 1234.0), ("​1,000", 1000.0), ("1 ,000", 1000.0), ("−1,000", -1000.0),
    ("95,5", 95.5), ("0,125", 0.125), ("12,50", 12.5), ("0,5", 0.5), ("100,0", 100.0), ("012,345", 12.345),
    ("1.5", 1.5), ("1.234", 1.234), ("82.24%", 82.24), ("1e5", 100000.0),
    ("1.234.567", 1234567.0), ("1,234,567", 1234567.0), ("1.234,5", 1234.5), ("1,234.5", 1234.5),
    ("1.234.567,89", 1234567.89), ("1,234,567.89", 1234567.89),
    ("abc", None), ("", None), ("1,2,3", None), ("1.23.4", None), ("nan", None), ("inf", None), (",", None),
    ("1,", None), (",5", None), ("1,234,5", None),
)


def case_mot_luat():
    for s, want in BANG:
        a, b = C.so(s), C.so_bang(s)
        check("(1) so(%r) = %r" % (s, want), a == want, a)
        check("(1) so_bang(%r) == so" % s, b == a, (a, b))
        n = synthesis._num(s)
        check("(1) synthesis._num(%r) == so" % s, n == a, (n, a))
    check("(1) so_bang la alias cua so", C.so_bang is C.so)

    # enrich_rows: dung ca hai phia tu / mau la chuoi
    for s, want in BANG:
        r = MetricsComputer.enrich_rows([{"totalPlanQty": s, "totalActualQty": "500"}])[0]
        k = C.ty_le_dat(500, want) if want is not None else None
        check("(1) enrich totalPlanQty %r -> %r" % (s, k), r.get("plan_attainment_percent") == k, r)
    r = MetricsComputer.enrich_rows([{"totalPlanQty": "1,000", "totalActualQty": "500"}])[0]
    check("(1) repro tester: '1,000'/'500' = 50%", r.get("plan_attainment_percent") == 50.0, r)
    r = MetricsComputer.enrich_rows([{"totalPlanQty": "2,000", "totalActualQty": "1,500"}])[0]
    check("(1) '1,500'/'2,000' = 75%", r.get("plan_attainment_percent") == 75.0, r)

    # nhan_dinh doc cot % qua chi_so -> cung so
    for s, want in BANG:
        if want is None:
            continue
        o = N.nhan_dinh([{"line": "L1", "plan_attainment_percent": s}], "production", ky=("2026-09-01", "2026-09-30"))
        got = [x["gia_tri"] for x in o["trang_thai"] if x["chi_so"] == "plan_attainment"]
        check("(1) nhan_dinh %r -> %r" % (s, want), got == [want], got)

    # _sap_theo: thu tu theo chuoi == thu tu theo so()
    co_so = [(s, w) for s, w in BANG if w is not None]
    rows = [{"v": s, "i": i} for i, (s, _w) in enumerate(co_so)]
    for di in ("asc", "desc"):
        out, da = _sap_theo([dict(r) for r in rows], {"field": "v", "direction": di})
        got = [C.so(r["v"]) for r in out]
        want = sorted((w for _s, w in co_so), reverse=(di == "desc"))
        check("(1) _sap_theo %s theo cung so" % di, da and got == want, (got, want))


# ---------------------------------------------------------------- (2)
def case_am():
    check("(2) oa lich am van ra so", C.oa(-100, 50) == 150.0, C.oa(-100, 50))
    check("(2) oa loss am > 100", round(C.oa(480, -100), 2) == 120.83, C.oa(480, -100))
    check("(2) oa mau 0 -> None", C.oa(0, 5) is None and C.oa(0.0, 0) is None)
    check("(2) oq san luong am van ra so", C.oq(-10, 0) == 100.0 and C.oq(-10, -20) == -100.0,
          (C.oq(-10, 0), C.oq(-10, -20)))
    check("(2) oq mau 0 -> None", C.oq(0, 5) is None)
    rac = (None, float("nan"), float("inf"), -float("inf"), "rac", Decimal("-5"), True, False, [], {}, 10 ** 400, "")
    for x in rac:
        for y in rac + (0, 5, -5):
            try:
                v1, v2 = C.oa(x, y), C.oq(x, y)
                ok = all(v is None or math.isfinite(v) for v in (v1, v2))
            except Exception as e:  # noqa: BLE001
                ok, v1 = False, e
            check("(2) oa/oq(%r, %r) khong nem, huu han" % (x, y), ok, v1)
    check("(2) oa Decimal am", C.oa(Decimal("-100"), Decimal("50")) == 150.0)
    # gop nhieu dong van chan mau am (H42 b khong doi)
    g = C.gop([{"work_minutes": -100, "loss_minutes": 0}], "oa")
    check("(2) gop oa mau am -> khong gop", g["gop"] is False, g)

    # _view_loss_machine (view may cong thang phut lich; view line lay max voi 0): lich am -> availability > 100
    # + ghi chu, nhu 12273de nhung co them nguyen nhan
    def may(cal):
        return {"cal_proc": {("L1-P", "2026-08-01", "S1"): cal}, "proc_line": {"L1-P": "L1"},
                "mc_loss": [{"equipment": "M1", "equipment_name": "May 1", "line": "L1", "process": "L1-P",
                             "shift": "S1", "date": "2026-08-01", "minutes": 60.0}]}
    data_notes.begin()
    rows = OeeService()._view_loss_machine(may(-480.0), ["equipment"])
    notes = data_notes.snapshot()["notes"]
    check("(2) loss_machine lich am: availability 112.5", rows and rows[0]["availability_pct"] == 112.5, rows)
    check("(2) loss_machine lich am: ghi chu vi + en",
          any(n[0].startswith("Số vô lý") and "phút lịch âm (-480)" in n[0] and "negative calendar minutes" in n[1]
              for n in notes), notes)
    data_notes.begin()
    rows = OeeService()._view_loss_machine(may(480.0), ["equipment"])
    check("(2) loss_machine binh thuong: khong ghi chu so vo ly",
          rows[0]["availability_pct"] == 87.5 and not data_notes.snapshot()["notes"], data_notes.snapshot())
    data_notes.begin()
    rows = OeeService()._view_loss_machine(may(0.0), ["equipment"])
    check("(2) loss_machine lich 0: availability None, khong ghi chu",
          rows[0]["availability_pct"] is None and not data_notes.snapshot()["notes"], data_notes.snapshot())

    # _view_oee: san luong am -> oq_pct co so + ghi chu "sản lượng âm"
    d = {"cal_proc": {("L1-P", "2026-08-01", "S1"): 480.0}, "proc_line": {"L1-P": "L1"},
         "line_loss": [{"line": "L1", "date": "2026-08-01", "shift": "S1", "minutes": 30.0, "productive": True}],
         "scans": [{"line": "L1", "date": "2026-08-01", "po": "", "qty": -50.0, "ideal_minutes": -50.0,
                    "no_tact_qty": 0.0}],
         "po": [{"line": "L1", "date": "2026-08-01", "plan": 100.0}],
         "defects": [{"line": "L1", "date": "2026-08-01", "qty": 0.0}],
         "scan_rows": 1, "scan_truncated": False, "defect_truncated": False}
    data_notes.begin()
    try:
        rows = OeeService()._view_oee(d, ["line"])
        notes = data_notes.snapshot()["notes"]
        check("(2) oee san luong am: oq_pct = 100 (co so)", rows and rows[0]["oq_pct"] == 100.0, rows)
        check("(2) oee san luong am: ghi chu", any("OQ" in n[0] and "sản lượng âm (-50)" in n[0] for n in notes),
              notes)
    except Exception as e:  # noqa: BLE001
        check("(2) _view_oee san luong am khong nem %r" % e, False)

    # nhan_dinh: OA tu lich am gan "bất thường" du % trong 0..100; OA > 100 cung vay
    ky = ("2026-09-01", "2026-09-30")
    o = N.nhan_dinh([{"line": "L1", "work_minutes": -100, "loss_minutes": -50, "availability_pct": 50.0},
                     {"line": "L2", "work_minutes": 480, "loss_minutes": -100, "availability_pct": 120.83},
                     {"line": "L3", "work_minutes": 480, "loss_minutes": 48, "availability_pct": 90.0}], "oee", ky=ky)
    tt = {(s["ten"], s["chi_so"]): s["trang_thai"] for s in o["trang_thai"]}
    check("(2) nhan_dinh OA mau am -> bat thuong", tt.get(("L1", "oa")) == N.TT_BAT_THUONG, o["trang_thai"])
    check("(2) nhan_dinh OA > 100 -> bat thuong", tt.get(("L2", "oa")) == N.TT_BAT_THUONG, o["trang_thai"])
    check("(2) nhan_dinh OA binh thuong khong bat thuong", tt.get(("L3", "oa")) != N.TT_BAT_THUONG, o["trang_thai"])
    bt = [b for b in o["bat_thuong"] if b["ten"] == "L1"]
    check("(2) ly do 'mẫu âm', so van hien 50", bt and bt[0]["ly_do"] == "mẫu âm" and bt[0]["gia_tri"] == 50.0, bt)
    vi, en = N.van_ban(o, True), N.van_ban(o, False)
    check("(2) van ban vi/en neu mau am", "mẫu âm" in vi and "negative denominator" in en, (vi, en))
    # xep hang khong lay dong bat thuong
    xh = [x for x in o["xep_hang"] if x["chi_so"] == "oa"]
    check("(2) xep hang OA khong co L1/L2", not xh, xh)
    o = N.nhan_dinh([{"line": "L1", "actualQty": -10, "defect_qty": 0, "oq_pct": 100.0}], "oee", ky=ky)
    check("(2) nhan_dinh OQ san luong am -> bat thuong",
          [s["trang_thai"] for s in o["trang_thai"] if s["chi_so"] == "oq"] == [N.TT_BAT_THUONG], o["trang_thai"])
    for rac_r in ({"line": "L1", "work_minutes": "rac", "availability_pct": 90},
                  {"line": "L1", "work_minutes": float("nan"), "availability_pct": 90},
                  {"line": "L1", "work_minutes": None, "availability_pct": 90},
                  {"line": "L1", "work_minutes": True, "availability_pct": 90}):
        try:
            o = N.nhan_dinh([rac_r], "oee", ky=ky)
            ok = [s["trang_thai"] for s in o["trang_thai"] if s["chi_so"] == "oa"] != [N.TT_BAT_THUONG]
        except Exception as e:  # noqa: BLE001
            ok = False
        check("(2) nhan_dinh work_minutes %r: khong nem, khong bat thuong" % (rac_r["work_minutes"],), ok)


def main():
    for fn in (case_mot_luat, case_am):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            check("%s nem loi %s: %s" % (fn.__name__, type(e).__name__, e), False)
    print("%s — %d loi / %d kiem" % ("DAT" if fails == 0 else "HONG", fails, total))
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
