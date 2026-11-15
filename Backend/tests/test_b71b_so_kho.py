# -*- coding: utf-8 -*-
"""B71b — o so cua kho (wh_service / supply_service) khong van ca bang, khong bia 0 cho o rac.

Luat (cung MUSE-C22 views_service): o THIEU (None/"") = 0 nhu cu; o CO ma rac / NaN / inf -> None;
chuoi VN/EN ("1.234,5", "1,234.5") doc qua chi_so.so; cho cong don bo qua dong None (tu va mau cung tap dong).
So voi ma goc 306567b (git show vao mktemp) tren dong hop le: ket qua y het.
Chay:  python tests/test_b71b_so_kho.py   (tu thu muc Backend). Khong goi Groq / MES / sun_dw.
"""
import importlib.util
import io
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import supply_service as SUP, wh_service as WH  # noqa: E402

BASE = "306567b"
HONG: list = []
N = 0


def ck(ten, ok):
    global N
    N += 1
    if not ok:
        HONG.append(ten)
        print("HONG:", ten)


# KHOAN-WH-COT-CHUANHAP-V1 (GS E264 / luat I.Q14, doc lap voi san pham):
# cot moi docs_not_received LUON co trong moi dong _view_grgi (thiet ke 3258:
# payload cu chi khac cot moi) nen phep so voi ban cu phai bo cot nay ra,
# roi kiem cot moi RIENG bang luat: actual None/0 va status khong phai
# CANCELLED (ma D019006 trong lookup.yaml prod_status).
_HUY = {"D019006", "CANCELLED"}


def _chua_nhan(row):
    a = row.get("actual_qty")
    if a is not None and a != 0:
        return False
    return str(row.get("status") or "").strip().upper() not in _HUY


def _bo_cot_moi(rows):
    return [{k: v for k, v in r.items() if k != "docs_not_received"} for r in rows]


def _cot_moi_dung(rows_in, moi, cu):
    """Moi dong ket qua: docs_not_received = so dong vao cung nhom chua nhan.
    Khoa nhom lay tu dong ban cu (chinh la dims hieu dung); month/date suy tu plan_date."""
    cot_so = {"docs", "plan_qty", "actual_qty", "fulfillment_pct"}
    for out, old in zip(moi, cu):
        dims = [k for k in old if k not in cot_so]
        dem = 0
        for r in rows_in:
            ok = True
            for d in dims:
                if d == "month":
                    gv = str(r.get("plan_date") or "")[:7]
                elif d == "date":
                    gv = r.get("plan_date")
                else:
                    gv = r.get(d, "")
                if gv != out[d]:
                    ok = False
                    break
            if ok and _chua_nhan(r):
                dem += 1
        if out.get("docs_not_received") != dem:
            return False
    return True


def nap_goc(rel, ten):
    """Nap ban goc 306567b cua app/adapters/<rel> thanh module trong goi app.adapters (import tuong doi van chay)."""
    t = tempfile.mkdtemp()
    try:
        src = subprocess.run(["git", "show", "%s:Backend/app/adapters/%s" % (BASE, rel)], capture_output=True,
                             check=True, cwd=os.path.dirname(__file__)).stdout
        p = os.path.join(t, rel)
        with open(p, "wb") as f:
            f.write(src)
        sp = importlib.util.spec_from_file_location("app.adapters." + ten, p)
        m = importlib.util.module_from_spec(sp)
        sys.modules["app.adapters." + ten] = m
        sp.loader.exec_module(m)
        return m
    finally:
        shutil.rmtree(t)


try:
    WH0 = nap_goc("wh_service.py", "wh_goc")
    SUP0 = nap_goc("supply_service.py", "supply_goc")
except Exception as e:  # noqa: BLE001
    WH0 = SUP0 = None
    print("KHONG nap duoc ma goc:", e)

rnd = random.Random(71)
HOP_LE = [0, 1, 7, 12.5, 100, -3, 0.0, "5", "12.5", "0", " 8 ", "-2.5", None, "", 1e6, 33]


def vq():
    return rnd.choice(HOP_LE)


def so_bang(a, b):
    if a is None or b is None:
        return a is b
    return a == b


# ---------------------------------------------------------------- 1. so voi goc tren >= 300 dong hop le
gr_raw = [{"planId": "P%d" % i, "grNo": "G%d" % i, "planQty": vq(), "actualQty": vq(),
           "material": {"code": "M%d" % (i % 5)}, "planDate": "2026-09-%02d" % (1 + i % 28)} for i in range(320)]
gi_raw = [dict(r) for r in gr_raw]
ins_raw = [{"qty": vq(), "ngQty": vq(), "sampleQty": vq(), "goodReceiptPlan": {"material": {"code": "M%d" % (i % 4)},
            "planDate": "2026-09-%02d" % (1 + i % 28), "goodReceiptPlanType": "PURCHASE"}} for i in range(320)]
if WH0:
    n_gr, o_gr = WH.WhService._norm_gr(gr_raw, "PURCHASE"), WH0.WhService._norm_gr(gr_raw, "PURCHASE")
    # B89: _norm_gr/_norm_gi them partner_name (ten doi tac); moi khoa khac y goc
    bo_ten = lambda ds: [{k: v for k, v in r.items() if k != "partner_name"} for r in ds]  # noqa: E731
    ck("norm_gr y goc (320 dong)", bo_ten(n_gr) == o_gr)
    ck("norm_gi y goc (320 dong)", bo_ten(WH.WhService._norm_gi(gi_raw)) == WH0.WhService._norm_gi(gi_raw))
    n_in, o_in = WH.WhService._norm_inspection(ins_raw), WH0.WhService._norm_inspection(ins_raw)
    ck("norm_inspection y goc (320 dong)", n_in == o_in)
    w, w0 = WH.WhService.__new__(WH.WhService), WH0.WhService.__new__(WH0.WhService)
    for dims in (["type"], ["month"], ["material"], ["date"]):
        moi_view = w._view_grgi(n_gr, dims, ["type", "month", "date", "material"])
        cu_view = w0._view_grgi(o_gr, dims, ["type", "month", "date", "material"])
        ck("view_grgi y goc dims=%s" % dims, _bo_cot_moi(moi_view) == cu_view)
        ck("view_grgi docs_not_received dung luat dims=%s" % dims,
           _cot_moi_dung(n_gr, moi_view, cu_view))
    for dims in (["qc_type"], ["month"], ["material"]):
        ck("view_inspection y goc dims=%s" % dims, w._view_inspection(n_in, dims) == w0._view_inspection(o_in, dims))

sup_rows = [{"qty": vq(), "currentQty": vq(), "deliveryQty": vq(), "planQty": vq(), "actualQty": vq(),
             "standQty": vq(), "closingQty": vq(), "bom": {"parentCode": "FG%d" % (i % 3)},
             "material": {"code": "M%d" % (i % 6)}, "inboundStatus": {"name": "IN_TRANSIT"},
             "etaDate": "2026-09-%02d" % (1 + i % 28), "grStatus": {"name": "OPEN"}} for i in range(320)]
if SUP0:
    S, S0 = SUP.SupplyService, SUP0.SupplyService
    ck("_stock_by_material y goc", S._stock_by_material(sup_rows) == S0._stock_by_material(sup_rows))
    ck("_in_transit y goc", S._in_transit(sup_rows, "2026-09-15") == S0._in_transit(sup_rows, "2026-09-15"))
    ck("_incoming_by_material y goc", S._incoming_by_material(sup_rows) == S0._incoming_by_material(sup_rows))
    for v in HOP_LE:
        a, b = SUP._f(v), SUP0._f(v)
        ck("supply._f hop le %r" % (v,), a == b)

# ---------------------------------------------------------------- 2. rac -> None, khong van
RAC = ["abc", "1.2.3", "--", object(), [1], {"a": 1}, "nan", "inf", "-inf", "NaN", float("nan"), float("inf"),
       float("-inf"), "1e999"]
for v in RAC:
    try:
        a, b = WH._so(v), SUP._f(v)
        ck("rac %s -> None" % type(v).__name__ + repr(v)[:12], a is None and b is None)
    except Exception as e:  # noqa: BLE001
        ck("rac van %r: %r" % (v, e), False)
for k in ("planQty", "actualQty"):
    r = WH.WhService._norm_gr([{"planQty": 5, "actualQty": 4, k: "abc"}], "X")[0]
    ck("norm_gr khong van voi rac (%s)" % k, r["plan_qty" if k == "planQty" else "actual_qty"] is None)
ck("_so thieu = 0", WH._so(None) == 0.0 and WH._so("") == 0.0 and WH._so("  ") == 0.0 and SUP._f(None) == 0.0)
ck("_so khong NaN lot", all(WH._so(v) is None or math.isfinite(WH._so(v)) for v in RAC))

# ---------------------------------------------------------------- 3. chuoi VN / EN
for v, kq in (("1.234,5", 1234.5), ("1,234.5", 1234.5), ("1.234.567", 1234567.0), ("95,5", 95.5)):
    ck("so(%r)=%r" % (v, kq), WH._so(v) == kq and SUP._f(v) == kq)
ck("norm_inspection chuoi VN", WH.WhService._norm_inspection(
    [{"qty": "1.234,5", "ngQty": "2,5", "sampleQty": "1,234.5"}])[0]["qty"] == 1234.5)

# ---------------------------------------------------------------- 4. cong don bo qua None (tu/mau cung tap)
w = WH.WhService.__new__(WH.WhService)
rows = [{"type": "A", "month": "2026-09", "plan_qty": 100.0, "actual_qty": 50.0},
        {"type": "A", "month": "2026-09", "plan_qty": None, "actual_qty": 40.0},   # thieu ke hoach: khong vao ty le
        {"type": "A", "month": "2026-09", "plan_qty": 100.0, "actual_qty": None}]  # thieu thuc te
o = w._view_grgi(rows, ["type"], ["type", "month"])[0]
ck("grgi tong bo None: plan=200 act=90", o["plan_qty"] == 200.0 and o["actual_qty"] == 90.0)
ck("grgi ty le tu/mau cung tap = 50%", o["fulfillment_pct"] == 50.0)
o = w._view_grgi([{"type": "A", "month": "m", "plan_qty": None, "actual_qty": None}], ["type"], ["type", "month"])[0]
ck("grgi moi o None -> None, khong 0", o["plan_qty"] is None and o["actual_qty"] is None and o["fulfillment_pct"] is None)
rows = [{"qc_type": "X", "month": "m", "result": "PASS", "qty": 100.0, "ng_qty": 5.0},
        {"qc_type": "X", "month": "m", "result": "FAIL", "qty": 100.0, "ng_qty": None},
        {"qc_type": "X", "month": "m", "result": "PASS", "qty": None, "ng_qty": 9.0}]
o = w._view_inspection(rows, ["qc_type"])[0]
ck("inspection tong bo None", o["qty"] == 200.0 and o["ng_qty"] == 14.0)
ck("inspection ng_rate tu/mau cung tap = 5%", o["ng_rate_pct"] == 5.0)

ck("_demand_by_fg bo o rac", SUP.SupplyService._demand_by_fg(
    [{"qty": "abc", "bom": {"parentCode": {"code": "F"}}}, {"qty": 4, "bom": {"parentCode": {"code": "F"}}}], False)[0] == {"F": 4.0})
ck("_stock_by_material bo rac", SUP.SupplyService._stock_by_material(
    [{"material": {"code": "M"}, "currentQty": "abc"}, {"material": {"code": "M"}, "currentQty": "3"}]) == {"M": 3.0})
ck("_incoming bo phieu rac", SUP.SupplyService._incoming_by_material(
    [{"material": {"code": "M"}, "planQty": "abc", "actualQty": 1},
     {"material": {"code": "M"}, "planQty": 10, "actualQty": 4}]) == {"M": 6.0})
ck("_in_transit bo dong rac", SUP.SupplyService._in_transit(
    [{"inboundStatus": {"name": "IN_TRANSIT"}, "material": {"code": "M"}, "deliveryQty": "abc", "etaDate": "2026-09-01"},
     {"inboundStatus": {"name": "IN_TRANSIT"}, "material": {"code": "M"}, "deliveryQty": 5, "etaDate": "2026-09-01"}],
    "2026-09-30")["M"]["soon"] == 5)

# nhap/xuat/ton: o rac -> trong, khong van, khong cong 0
s = SUP.SupplyService()
cols = s._inout_cols()
dw = [{"material_code": "M1", "material_name": "n", "start_known": True, **{kho: ("abc" if i == 0 else 2) for i, (_a, kho, _l) in enumerate(cols)}}]
try:
    rows_, _g, _u, _d = s._view_inout_dw(dw, "FAC01")
    lab0 = cols[0][2]
    ck("inout_dw o rac -> None", rows_[0][lab0] is None)
    ck("inout_dw o khac van la so", all(rows_[0][c[2]] == 2.0 for c in cols[1:] if c[2] in rows_[0]))
except Exception as e:  # noqa: BLE001
    ck("inout_dw khong van: %r" % e, False)
try:
    dw2 = dw + [dict(dw[0], **{cols[0][1]: 5})]
    r2 = s._view_inout_dw(dw2, "FAC01")[0]
    ck("inout_dw trung ma: None + 5 = 5 (bo None khi cong)", r2[0][cols[0][2]] == 5.0)
except Exception as e:  # noqa: BLE001
    ck("inout_dw trung ma khong van: %r" % e, False)

# B71b2: _view_inout_api cong don - acc khoi None (toan rac -> None; 1 hop le + rac -> hop le; toan thieu -> 0)
try:
    L = {a: l for a, _k, l in cols}
    rr = s._view_inout_api([{"material": {"code": "A"}, "closingQty": "abc", "currentQty": "abc", "grToWH": "x"}],
                           "FAC01", "2026-09")[0]
    ck("inout_api toan rac -> Ton cuoi None", rr[L["closingQty"]] is None)
    ck("inout_api toan rac -> Nhap kho None", rr[L["grToWH"]] is None)
    rr = s._view_inout_api([{"material": {"code": "A"}, "closingQty": "abc", "grToWH": "x"},
                            {"material": {"code": "A"}, "closingQty": 4, "grToWH": "y"},
                            {"material": {"code": "A"}, "closingQty": 3, "grToWH": 2}], "FAC01", "2026-09")[0]
    ck("inout_api 1 hop le + rac -> tong hop le", rr[L["closingQty"]] == 7.0 and rr[L["grToWH"]] == 2.0)
    rr = s._view_inout_api([{"material": {"code": "A"}, "closingQty": 5}], "FAC01", "2026-09")[0]
    ck("inout_api toan thieu -> 0", rr[L["grToWH"]] == 0.0 and rr[L["closingQty"]] == 5.0)
except Exception as e:  # noqa: BLE001
    ck("inout_api khong van: %r" % e, False)
# cac nhanh cong don khac: _tong (wh), dw trung ma (da co o tren), _demand/_stock/_incoming bo o rac, khong bia 0
ck("wh _tong toan None -> None", WH._tong([{"q": None}, {"q": None}], "q") is None)
ck("wh _tong 1 hop le + None", WH._tong([{"q": None}, {"q": 3.0}], "q") == 3.0)
ck("wh _tong rong -> 0", WH._tong([], "q") == 0.0)
ck("_stock_by_material hop le + rac", SUP.SupplyService._stock_by_material(
    [{"material": {"code": "M"}, "currentQty": "abc"}, {"material": {"code": "M"}, "currentQty": 6}]) == {"M": 6.0})
ck("_stock_by_material thieu o -> 0", SUP.SupplyService._stock_by_material(
    [{"material": {"code": "M"}}]) == {"M": 0.0})

print("DAT — 0 loi / %d ca" % N if not HONG else "HONG — %d loi / %d ca" % (len(HONG), N))
sys.exit(1 if HONG else 0)
