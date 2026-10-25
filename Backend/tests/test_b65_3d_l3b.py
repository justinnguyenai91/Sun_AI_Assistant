# -*- coding: utf-8 -*-
"""B65-3d L3b — dong kho (oee_range: line_loss_minutes / out_qty / defect_qty_manual ...) doi ten sang ten chuan roi
di qua CUNG chi_so.gop nhu duong API. So kho == so API tren cung du lieu; cot thieu / o rac -> None (khong 0);
gop = Σtu ÷ Σmau (khong trung binh %). Dot bien: bo mot anh xa ten, doi gop sang trung binh % -> phai DO.
Chay: python tests/test_b65_3d_l3b.py (tu Backend). 0 Groq / MES / sun_dw."""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import chi_so  # noqa: E402

N = [0]
CHIEU = ("oa", "op", "oq", "oee", "yield", "ty_le_loi")

# (work, loss, ideal, out, defect) moi dong line x ngay; gia tri giong nhau o hai ben, chi khac TEN cot
GOC = [(480.0, 60.0, 300.0, 1000.0, 20.0), (450.0, 30.0, 380.0, 2500.0, 10.0), (600.0, 120.0, 330.0, 400.0, 40.0)]


def dong_kho(w, lo, im, out, df):
    return {"date": "2026-09-01", "line_code": "L1", "work_minutes": w, "line_loss_minutes": lo,
            "ideal_minutes": im, "out_qty": out, "defect_qty_manual": df, "no_tact_qty": 0.0}


def dong_api(w, lo, im, out, df):
    return {"work_minutes": w, "loss_minutes": lo, "operating_minutes": w - lo, "ideal_minutes": im,
            "actual_qty": out, "defect_qty": df}


def gia_tri(rows, kho):
    rs = chi_so.chuan_kho(rows) if kho else rows
    return {k: chi_so.gop(rs, k) for k in ("oa", "op", "oq", "oee")}


def so_sanh():
    """Danh sach loi khi so kho != so API (rong = dung)."""
    loi = []
    k = gia_tri([dong_kho(*r) for r in GOC], True)
    a = gia_tri([dong_api(*r) for r in GOC], False)
    for ten in k:
        if not (k[ten]["gop"] and a[ten]["gop"]) or abs(k[ten]["gia_tri"] - a[ten]["gia_tri"]) > 0.01:
            loi.append((ten, k[ten]["gia_tri"], a[ten]["gia_tri"], k[ten]["ly_do_ma"]))
    return loi


def check(ten, ok, ct=""):
    N[0] += 1
    if not ok:
        HONG.append("%s %s" % (ten, ct))
        print("HONG:", ten, ct)


HONG = []
# --- 1. kho == API (OA/OP/OQ/OEE), va so tay
check("kho == API tren cung du lieu", not so_sanh(), so_sanh())
k = gia_tri([dong_kho(*r) for r in GOC], True)
w, lo, im = sum(r[0] for r in GOC), sum(r[1] for r in GOC), sum(r[2] for r in GOC)
out, df = sum(r[3] for r in GOC), sum(r[4] for r in GOC)
oa, op, oq = (w - lo) / w * 100, im / (w - lo) * 100, (out - df) / out * 100
check("OA = Σ(work-loss)/Σwork", abs(k["oa"]["gia_tri"] - round(oa, 2)) < 0.006, k["oa"])
check("OP = Σideal/Σoperating", abs(k["op"]["gia_tri"] - round(op, 2)) < 0.006, k["op"])
check("OQ = Σ(out-defect)/Σout", abs(k["oq"]["gia_tri"] - round(oq, 2)) < 0.006, k["oq"])
check("OEE = OA x OP x OQ (chua lam tron)", abs(k["oee"]["gia_tri"] - round(oa * op * oq / 10000, 2)) < 0.006,
      k["oee"])
tb = sum((r[0] - r[1]) / r[0] * 100 for r in GOC) / len(GOC)
check("OA gop KHAC trung binh % tung dong (Σ/Σ)", abs(k["oa"]["gia_tri"] - tb) > 0.05)
# yield / ty le loi (kho: out_qty / defect_qty_manual)
for ten, mong in (("yield", round((out - df) / out * 100, 2)), ("defect", round(df / out * 100, 2))):
    g = chi_so.gop(chi_so.chuan_kho([dong_kho(*r) for r in GOC]), ten)
    ga = chi_so.gop([dong_api(*r) for r in GOC], ten)
    check("%s kho == API" % ten, g["gop"] and ga["gop"] and g["gia_tri"] == ga["gia_tri"], (g, ga))

# --- 2. doi ten
d = chi_so.chuan_kho([dong_kho(*GOC[0])])[0]
check("ten chuan co mat", all(c in d for c in ("loss_minutes", "actual_qty", "defect_qty", "operating_minutes")), d)
check("ten kho bien mat", not any(c in d for c in ("line_loss_minutes", "out_qty", "defect_qty_manual")), d)
check("operating = work - loss", d["operating_minutes"] == 420.0, d)
check("cot la (date, line_code) giu nguyen", d["date"] == "2026-09-01" and d["line_code"] == "L1", d)
check("khong sua dong goc", "out_qty" in dong_kho(*GOC[0]) and chi_so.chuan_kho([]) == [])

# --- 3. thieu / rac -> None, khong 0
r = dong_kho(*GOC[0]); r["work_minutes"] = None
d = chi_so.chuan_kho([r])[0]
check("work None -> operating None (khong 0)", d["operating_minutes"] is None, d)
g = chi_so.gop(chi_so.chuan_kho([r, dong_kho(*GOC[1])]), "oa")
check("work None -> OA khong gop, gia_tri None", g["gop"] is False and g["gia_tri"] is None, g)
r = dong_kho(*GOC[0]); r["out_qty"] = "rac"
g = chi_so.gop(chi_so.chuan_kho([r]), "oq")
check("out_qty rac -> OQ None", g["gia_tri"] is None, g)
r = dong_kho(*GOC[0]); r["line_loss_minutes"] = float("nan")
d = chi_so.chuan_kho([r])[0]
check("loss NaN -> operating None, OA None", d["operating_minutes"] is None
      and chi_so.gop([d], "oa")["gia_tri"] is None, d)
r = dong_kho(*GOC[0]); del r["defect_qty_manual"]
g = chi_so.gop(chi_so.chuan_kho([r]), "oq")
check("thieu cot loi -> OQ None (khong 100%)", g["gia_tri"] is None, g)
check("khong dong -> khong gop", chi_so.gop(chi_so.chuan_kho([]), "oee")["gia_tri"] is None)

# --- 4. dot bien: phai DO
goc_map = dict(chi_so.COT_KHO_ANH_XA)
for cot in list(goc_map):
    del chi_so.COT_KHO_ANH_XA[cot]
    try:
        check("DOT BIEN bo anh xa %s -> so kho lech API" % cot, bool(so_sanh()))
    finally:
        chi_so.COT_KHO_ANH_XA[cot] = goc_map[cot]
check("hoan nguyen anh xa -> dung lai", not so_sanh())

goc_gop = chi_so._gop_mot


def gop_tb_pct(rows, ten):
    """Sai co y: trung binh % tung dong thay cho Σ/Σ."""
    vs = [chi_so.tinh_dong(r, ten) for r in rows]
    vs = [v for v in vs if v is not None]
    if not vs:
        return goc_gop(rows, ten)
    return {"chi_so": ten, "gop": True, "cach_gop_ma": {"ma": "tb"}, "ly_do_ma": [], "tu": 1.0, "mau": 1.0,
            "gia_tri": round(sum(vs) / len(vs), 2), "so_dong": len(rows)}


chi_so._gop_mot = gop_tb_pct
try:
    # yield co tinh_tu_dong -> trung binh % tung dong lech Σ/Σ tren du lieu khong deu
    g_sai = chi_so.gop(chi_so.chuan_kho([dong_kho(*r) for r in GOC]), "yield")["gia_tri"]
finally:
    chi_so._gop_mot = goc_gop
g_dung = chi_so.gop(chi_so.chuan_kho([dong_kho(*r) for r in GOC]), "yield")["gia_tri"]
check("DOT BIEN trung binh % -> khac Σ/Σ (do)", g_sai != g_dung, (g_sai, g_dung))
check("hoan nguyen _gop_mot", chi_so._gop_mot is goc_gop)

print("%s — %d loi / %d ca" % ("DAT" if not HONG else "HONG", len(HONG), N[0]))
if HONG:
    sys.exit(1)
