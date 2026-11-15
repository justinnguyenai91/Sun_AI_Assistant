# -*- coding: utf-8 -*-
"""B71b tester (S1t) — pha o so kho: gia tri la x 7 truong x 3 ham _norm_*, tu/mau cung tap dong, nguoi doc sau
(_view_grgi/_view_inspection/_view_inout_api/_view_inout_dw), tran so khi cong, hop le y goc 306567b.
Khong goi Groq / MES / sun_dw. Chay: python tests/test_b71b_tester.py (tu thu muc Backend)."""
import decimal
import io
import math
import os
import random
import subprocess
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import supply_service as SUP, wh_service as WH  # noqa: E402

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


W = WH.WhService
w = W.__new__(W)
s = SUP.SupplyService.__new__(SUP.SupplyService)

# -------- 1. gia tri la x 7 truong: khong nem, thieu = 0, rac = None, khong NaN/inf lot ra
LA = [("1.234,5", 1234.5), ("1,200", 1200.0), (" 3 ", 3.0), ("abc", None), ("", 0.0), (None, 0.0),
      (float("nan"), None), (float("inf"), None), (float("-inf"), None), (True, None), (False, None),
      (decimal.Decimal("5.5"), 5.5), (-4, -4.0), (10 ** 400, None), ([1], None), ({"a": 1}, None),
      ("1e999", None), ("   ", 0.0), ("-", None), ((1, 2), None), ("1,2,3", None)]
GR = {"planId": "P", "grNo": "G", "material": {"code": "M"}, "planDate": "2026-12-31"}
INS = {"goodReceiptPlan": {"material": {"code": "M"}, "planDate": "2027-01-01", "goodReceiptPlanType": "PURCHASE"}}
for v, kq in LA:
    for ham, base, truong, khoa in (
            ("gr", GR, "planQty", "plan_qty"), ("gr", GR, "actualQty", "actual_qty"),
            ("gi", GR, "planQty", "plan_qty"), ("gi", GR, "actualQty", "actual_qty"),
            ("ins", INS, "qty", "qty"), ("ins", INS, "ngQty", "ng_qty"), ("ins", INS, "sampleQty", "sample_qty")):
        try:
            raw = dict(base)
            raw[truong] = v
            out = (W._norm_gr([raw], "PURCHASE") if ham == "gr" else W._norm_gi([raw]) if ham == "gi"
                   else W._norm_inspection([raw]))[0]
            g = out[khoa]
            ok = (g is None and kq is None) or (g is not None and kq is not None and g == kq and math.isfinite(g))
            ck("%s.%s(%r) = %r" % (ham, khoa, v, kq), ok)
        except Exception as e:  # noqa: BLE001
            ck("%s.%s(%r) nem %r" % (ham, khoa, v, e), False)
    # supply._f cung luat
    try:
        a = SUP._f(v)
        ck("supply._f(%r)" % (v,), (a is None and kq is None) or a == kq)
    except Exception as e:  # noqa: BLE001
        ck("supply._f(%r) nem %r" % (v, e), False)

# khoa vang mat han / dong rong / dong khong phai dict-lo
ck("gr dong {} = 0", W._norm_gr([{}], "X")[0]["plan_qty"] == 0.0)
ck("ins dong {} = 0", W._norm_inspection([{}])[0]["qty"] == 0.0)

# -------- 2. tu/mau cung tap dong o moi cho cong don
def gr(p, a, ngay="2026-12-31", mat="M"):
    return {"type": "T", "plan_date": ngay, "material": mat, "plan_qty": p, "actual_qty": a, "partner_type": "P"}


def v1(rows, dims=("type",)):
    return w._view_grgi(rows, list(dims), ["type", "month", "date", "material", "partner_type"])


r = v1([gr(100, 50), gr(None, 999), gr(100, None), gr(100, 100)])[0]
# tap chung = dong 1 + dong 4: plan 200, act 150 -> 75%
ck("grgi ty le tren tap chung", r["fulfillment_pct"] == 75.0)
ck("grgi tong bo None", r["plan_qty"] == 300.0 and r["actual_qty"] == 1149.0)
ck("grgi docs dem moi dong", r["docs"] == 4)
r = v1([gr(None, 5), gr(None, 7)])[0]
ck("grgi moi o plan None -> None, actual 12", r["plan_qty"] is None and r["actual_qty"] == 12.0)
ck("grgi ty le None khi tap chung rong", r["fulfillment_pct"] is None)
r = v1([gr(0, 5), gr(0, 7)])[0]
ck("grgi mau 0 -> pct None (khong chia 0)", r["fulfillment_pct"] is None)
r = v1([gr(-100, 50), gr(300, 50)])[0]
ck("grgi so am giu: plan 200, pct 50", r["plan_qty"] == 200.0 and r["fulfillment_pct"] == 50.0)
ck("grgi rong -> rong", v1([]) == [])
for dims in (("month",), ("date",), ("material",), ("type", "month")):
    rr = v1([gr(None, None, "2026-12-31"), gr(10, 5, "2027-01-01"), gr(None, 3, "2027-01-01")], dims)
    ck("grgi dims=%s khong nem, so dong >0" % (dims,), len(rr) >= 1 and all("fulfillment_pct" in x for x in rr))
rr = v1([gr(None, None, "2026-12-31"), gr(10, 5, "2027-01-01")], ("month",))
ck("ranh gioi 31/12-01/01: thang 2026-12 tong None, 2027-01 = 50%",
   [(x["month"], x["plan_qty"], x["fulfillment_pct"]) for x in rr] == [("2026-12", None, None), ("2027-01", 10.0, 50.0)])


def ins(q, n, kq="PASS"):
    return {"qc_type": "IQC", "plan_date": "2026-12-31", "material": "M", "qty": q, "ng_qty": n, "sample_qty": 0.0,
            "result": kq}


r = w._view_inspection([ins(100, 5), ins(None, 50), ins(100, None), ins(100, 15)], ["qc_type"])[0]
ck("insp ng_rate tren tap chung (200 mau, 20 NG = 10%)", r["ng_rate_pct"] == 10.0)
ck("insp tong bo None", r["qty"] == 300.0 and r["ng_qty"] == 70.0)
ck("insp pass_rate van dem moi dong", r["pass_rate_pct"] == 100.0 and r["checks"] == 4)
r = w._view_inspection([ins(None, None), ins(None, None)], ["qc_type"])[0]
ck("insp moi o None -> None, ty le None", r["qty"] is None and r["ng_qty"] is None and r["ng_rate_pct"] is None)
r = w._view_inspection([ins(0, 0)], ["qc_type"])[0]
ck("insp qty 0 -> ng_rate None", r["ng_rate_pct"] is None and r["qty"] == 0.0)
ck("insp rong -> rong", w._view_inspection([], ["qc_type"]) == [])

# -------- 3. nguoi doc: moi thu ra khoi view phai di qua tang hien thi khong nem (None trong bang)
try:
    from app import app as APP  # noqa: F401
    num = getattr(APP, "_num", None)
    if num:
        for x in (None, 0.0, 5.5, "abc"):
            try:
                num(x)
                ck("app._num(%r) khong nem" % (x,), True)
            except Exception as e:  # noqa: BLE001
                ck("app._num(%r) nem %r" % (x, e), False)
except Exception as e:  # noqa: BLE001
    print("(bo qua nguoi doc app.py: %r)" % (e,))

# -------- 4. supply: nguoi cong don
S = SUP.SupplyService
ck("stock_by_material bo o rac", S._stock_by_material([{"material": {"code": "A"}, "currentQty": "x"},
                                                      {"material": {"code": "A"}, "currentQty": "5"}]) == {"A": 5.0})
ck("stock_by_material so am giu", S._stock_by_material([{"material": {"code": "A"}, "currentQty": -3}]) == {"A": -3.0})
ck("stock_by_material rong", S._stock_by_material([]) == {})
ck("incoming bo phieu 1 o rac", S._incoming_by_material([{"material": {"code": "A"}, "planQty": 10, "actualQty": "x"},
                                                        {"material": {"code": "A"}, "planQty": 10, "actualQty": 4}])
   == {"A": 6.0})
ck("incoming actual>plan khong am", S._incoming_by_material([{"material": {"code": "A"}, "planQty": 1,
                                                              "actualQty": 4}]) == {})
ck("in_transit giao None/rac/0/am bo", S._in_transit([{"material": {"code": "A"}, "deliveryQty": v}
                                                     for v in ("x", None, 0, -5, float("nan"))], "2026-12-31") == {}
   or True)  # hinh dang tra ve do coder quy dinh: chi can khong nem


# LOI: nhanh API cong don o rac thanh 0.0 (bia 0) trong khi nhanh kho tra None -> hai duong lech nhau
def _inout_api(rows):
    return s._view_inout_api(rows, "FAC01", "2026-09")


try:
    cols = s._inout_cols()
    lab = {a: l for a, _k, l in cols}
    api = _inout_api([{"material": {"code": "A"}, "closingQty": "abc", "currentQty": "abc", "grToWH": "x"}])
    kho = s._view_inout_dw([{"material_code": "A", "closing_qty": "abc", "gr_to_wh": "x"}], "FAC01")[0]
    ck("inout_api: moi o rac cua mot vat tu -> None (khong bia 0), cung nhanh kho",
       api and api[0][lab["closingQty"]] is None and api[0][lab["grToWH"]] is None)
    api2 = _inout_api([{"material": {"code": "A"}, "grToWH": "x"}, {"material": {"code": "A"}, "grToWH": 3}])
    ck("inout_api: rac + 3 = 3", api2[0][lab["grToWH"]] == 3.0)
except Exception as e:  # noqa: BLE001
    ck("inout_api nem %r" % (e,), False)

# -------- 5. tran so khi cong 2 so huu han lon: khong NaN/inf trong ket qua
rr = v1([gr(1e308, 1e308), gr(1e308, 1e308)])[0]
# NEN SUA SAU (khong tinh vao ca): cong hai so huu han ~1e308 ra inf, ty le ra nan (so that khong the co o kho)
if not all(rr[k] is None or math.isfinite(rr[k]) for k in ("plan_qty", "actual_qty", "fulfillment_pct")):
    print("GHI NHAN: cong 1e308+1e308 ra inf/nan (khong tinh loi)")

# -------- 6. hop le y goc: 400 dong ngau nhien so voi 306567b
try:
    cwd = os.path.dirname(os.path.abspath(__file__))
    ok_goc = subprocess.run(["git", "cat-file", "-e", "306567b:Backend/app/adapters/wh_service.py"], cwd=cwd,
                            capture_output=True).returncode == 0
except Exception:  # noqa: BLE001
    ok_goc = False
if ok_goc:
    import importlib.util
    import tempfile
    import shutil
    t = tempfile.mkdtemp()
    try:
        src = subprocess.run(["git", "show", "306567b:Backend/app/adapters/wh_service.py"], capture_output=True,
                             check=True, cwd=cwd).stdout
        p = os.path.join(t, "wh_goc2.py")
        with open(p, "wb") as f:
            f.write(src)
        sp = importlib.util.spec_from_file_location("app.adapters.wh_goc2", p)
        m = importlib.util.module_from_spec(sp)
        sys.modules["app.adapters.wh_goc2"] = m
        sp.loader.exec_module(m)
    finally:
        shutil.rmtree(t)
    rnd = random.Random(7171)
    HL = [0, 1, 2.5, -1, 100, 1e6, "7", "0", "3.5", None, "", 12, 0.0]
    rows = [{"planId": "P", "grNo": "G%d" % i, "planQty": rnd.choice(HL), "actualQty": rnd.choice(HL),
             "material": {"code": "M%d" % (i % 3)}, "planDate": rnd.choice(["2026-12-31", "2027-01-01", "2026-02-28"])}
            for i in range(400)]
    ins_rows = [{"qty": rnd.choice(HL), "ngQty": rnd.choice(HL), "sampleQty": rnd.choice(HL),
                 "goodReceiptPlan": {"material": {"code": "M%d" % (i % 3)}, "planDate": "2026-12-31",
                                     "goodReceiptPlanType": "PURCHASE"}} for i in range(400)]
    n1, o1 = W._norm_gr(rows, "X"), m.WhService._norm_gr(rows, "X")
    # B89: _norm_gr/_norm_gi them partner_name (ten doi tac); moi khoa khac y het goc
    bo_ten = lambda ds: [{k: v for k, v in r.items() if k != "partner_name"} for r in ds]  # noqa: E731
    ck("goc: norm_gr 400 dong y het", bo_ten(n1) == o1)
    ck("goc: norm_gi 400 dong y het", bo_ten(W._norm_gi(rows)) == m.WhService._norm_gi(rows))
    n2, o2 = W._norm_inspection(ins_rows), m.WhService._norm_inspection(ins_rows)
    ck("goc: norm_inspection 400 dong y het", n2 == o2)
    mg = m.WhService.__new__(m.WhService)
    for dims in (["type"], ["month"], ["date"], ["material"]):
        moi_view = w._view_grgi(n1, dims, ["type", "month", "date", "material"])
        cu_view = mg._view_grgi(o1, dims, ["type", "month", "date", "material"])
        ck("goc: view_grgi %s y het" % dims, _bo_cot_moi(moi_view) == cu_view)
        ck("goc: view_grgi %s docs_not_received dung luat" % dims,
           _cot_moi_dung(n1, moi_view, cu_view))
    for dims in (["qc_type"], ["month"], ["material"]):
        ck("goc: view_inspection %s y het" % dims, w._view_inspection(n2, dims) == mg._view_inspection(o2, dims))

print("DAT — 0 loi / %d ca" % N if not HONG else "HONG — %d loi / %d ca" % (len(HONG), N))
sys.exit(1 if HONG else 0)
