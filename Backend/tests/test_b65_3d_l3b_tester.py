# -*- coding: utf-8 -*-
"""B65-3d L3b S3 tester — doi ten cot kho -> ten chuan (chi_so.chuan_kho) + _load_dw_oee.
(1) ~400 ca ngau nhien (seed co dinh): dong kho di duong THAT _load_dw_oee -> _view_oee == tinh tay Σ/Σ == duong API
    (data dict dung cung gia tri, kieu _load) cho OA/OP/OQ/OEE; hai nha may khong lan.
(2) bien: work=0, loss>work, out=0, defect>out, ideal None, no_tact, chuoi "1.234,5", NaN/inf, None, bool, am,
    thieu cot trong nhom -> None khong 0.
(3) dot bien: bo tung anh xa COT_KHO_ANH_XA, None->0, bo operating = work - loss -> phai DO.
0 Groq / MES / kho that. Chay: python tests/test_b65_3d_l3b_tester.py (tu Backend)."""
import asyncio
import copy
import io
import math
import os
import random
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, dw_reader, oee_service as oe, supply_service as ss  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import chi_so  # noqa: E402

N = [0]
HONG = []


def check(ten, ok, ct=""):
    N[0] += 1
    if not ok:
        HONG.append(ten)
        print("HONG:", ten, ct)


def kho_row(ln, d, w, lo, out, df, im, nt=0.0):
    return {"date": d, "line_code": ln, "work_minutes": w, "line_loss_minutes": lo, "out_qty": out,
            "defect_qty_manual": df, "ideal_minutes": im, "no_tact_qty": nt}


class _Sup:
    def __init__(self, store):
        self.store = store

    async def _dw_checked(self, plan, routing, ym, read, period):
        rows = self.store.get(routing)
        if rows is None:
            return None
        return routing, {}, {"rows": copy.deepcopy(rows), "snapshot": "2026-10-01"}


def chay_kho(rows_by_fac, fac, dims=("line",), d_from="2026-09-01", d_to="2026-09-30"):
    """Duong THAT _load_dw_oee -> _view_oee. Tra (rows, data) hoac (None, None) khi _load_dw_oee tra None."""
    sv = oe.OeeService()
    real = (ss.get_supply_service, dw_reader.enabled, gio_vn.thang_da_qua)
    ss.get_supply_service = lambda: _Sup(rows_by_fac)
    dw_reader.enabled = lambda: True
    gio_vn.thang_da_qua = lambda m, now: True
    try:
        data_notes.begin()
        plan = {"filters": {"factoryCode": fac}}
        data = asyncio.run(sv._load_dw_oee(plan, fac, d_from, d_to, list(dims)))
        if data is None:
            return None, None
        return sv._view_oee(data, list(dims)), data
    finally:
        ss.get_supply_service, dw_reader.enabled, gio_vn.thang_da_qua = real


def api_data(rows):
    """Dict kieu _load (API) tu cung gia tri: phut lich / dung / quet / loi."""
    cal, pl, ll, sc, df = {}, {}, [], [], []
    for r in rows:
        ln, d = r["line_code"], r["date"]
        if r["work_minutes"] is not None:
            pl[ln] = ln
            cal[(ln, d, "?")] = cal.get((ln, d, "?"), 0.0) + r["work_minutes"]
        if r["line_loss_minutes"]:
            ll.append({"line": ln, "process": None, "date": d, "shift": "?", "minutes": r["line_loss_minutes"],
                       "productive": True, "classification": None, "loss_cls": None, "reason": None})
        sc.append({"line": ln, "date": d, "po": "", "qty": r["out_qty"], "ideal_minutes": r["ideal_minutes"],
                   "no_tact_qty": r["no_tact_qty"]})
        if r["defect_qty_manual"]:
            df.append({"line": ln, "date": d, "qty": r["defect_qty_manual"]})
    return {"cal_proc": cal, "proc_line": pl, "line_loss": ll, "mc_loss": [], "po": [], "defects": df, "scans": sc,
            "scan_off_range": 0, "scan_rows": sum(1 for r in rows if r["out_qty"] > 0), "scan_truncated": False,
            "defect_truncated": False}


def tay(rows):
    """Σ/Σ tinh tay cho MOT nhom (tat ca dong). (oa, op, oq, oee) chua lam tron; None khi khong tinh duoc."""
    W = sum(r["work_minutes"] for r in rows if r["work_minutes"] is not None)
    L = sum(r["line_loss_minutes"] for r in rows)
    A = sum(r["out_qty"] for r in rows)
    D = sum(r["defect_qty_manual"] for r in rows)
    IM = sum(r["ideal_minutes"] for r in rows)
    oa = (W - L) / W * 100 if W > 0 else None
    op = IM / (W - L) * 100 if (W - L) > 0 else None
    if sum(r["no_tact_qty"] for r in rows) > 0:
        op = None
    oq = (A - D) / A * 100 if A != 0 else None
    oee = oa * op * oq / 10000 if None not in (oa, op, oq) else None
    return oa, op, oq, oee


def gan(a, b):
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= 0.011


def so_hang(r, t):
    return all(gan(r[k], None if v is None else round(v, 2))
               for k, v in zip(("oa_pct", "op_pct", "oq_pct", "oee_pct"), t))


# ============================================================ 1. ngau nhien ~400 ca, kho == API == tay
rng = random.Random(65_3_4)
lech = []
ncase = 0
for it in range(400):
    nline = rng.randint(1, 3)
    ndays = rng.randint(1, 4)
    rows = []
    for li in range(nline):
        for di in range(ndays):
            w = rng.choice([480.0, 450.0, 600.0, 0.0, round(rng.uniform(100, 700), 1)])
            lo = rng.choice([0.0, 0.0, round(rng.uniform(0, w + 100), 1)])  # co the loss > work
            out = rng.choice([0.0, round(rng.uniform(10, 3000))])
            df = rng.choice([0.0, 0.0, round(rng.uniform(0, out * 1.2 + 1))])  # co the defect > out
            im = rng.choice([0.0, round(rng.uniform(0, w * 1.1), 1)])
            nt = rng.choice([0.0, 0.0, 0.0, 5.0])
            rows.append(kho_row("L%d" % li, "2026-09-%02d" % (di + 1), w, lo, out, df, im, nt))
    if not any(r["out_qty"] > 0 for r in rows):
        continue
    ncase += 1
    got, data = chay_kho({"FAC01": rows}, "FAC01")
    if got is None:
        lech.append(("None", it))
        continue
    sv = oe.OeeService()
    data_notes.begin()
    api = sv._view_oee(api_data(rows), ["line"])
    # kho == API (tu _view_oee tren cung gia tri)
    ka = {r["line"]: r for r in got}
    aa = {r["line"]: r for r in api}
    if ka.keys() != aa.keys():
        lech.append(("khoa", it, ka.keys(), aa.keys()))
        continue
    for ln, kr in ka.items():
        ar = aa[ln]
        for c in ("oa_pct", "op_pct", "oq_pct", "oee_pct", "work_minutes", "loss_minutes", "operating_minutes",
                  "actual_qty", "ideal_minutes", "defect_count"):
            if kr[c] != ar[c]:
                lech.append((c, it, ln, kr[c], ar[c]))
        sub = [r for r in rows if r["line_code"] == ln]
        t = tay(sub)
        # nhom co ngay khong lich (work None khong xay ra o day) -> so voi tay
        if not so_hang(kr, t):
            lech.append(("tay", it, ln, [kr[k] for k in ("oa_pct", "op_pct", "oq_pct", "oee_pct")], t))
check("1. ~400 ca ngau nhien: kho == API == tinh tay Σ/Σ (%d ca chay)" % ncase, not lech, lech[:3])
check("1. so ca chay >= 300", ncase >= 300, ncase)

# ============================================================ gop nhieu line/ngay theo month va khong lan nha may
A = [kho_row("L1", "2026-09-01", 480.0, 60.0, 1000.0, 20.0, 300.0), kho_row("L1", "2026-09-02", 600.0, 0.0, 10.0, 0.0, 5.0)]
B = [kho_row("L1", "2026-09-01", 100.0, 10.0, 500.0, 50.0, 80.0)]
r1, _ = chay_kho({"FAC01": A, "DJVN1": B}, "FAC01", dims=("line", "month"))
r2, _ = chay_kho({"FAC01": A, "DJVN1": B}, "DJVN1", dims=("line", "month"))
tA, tB = tay(A), tay(B)
check("2. line x month gop Σ/Σ FAC01 == tay (khong trung binh %)", r1 and len(r1) == 1 and so_hang(r1[0], tA), (r1, tA))
check("2. DJVN1 khong lan so FAC01", r2 and len(r2) == 1 and so_hang(r2[0], tB) and r2[0]["work_minutes"] == 100.0, r2)
check("2. FAC01 work 1080 (khong cong dong DJVN)", r1[0]["work_minutes"] == 1080.0, r1[0]["work_minutes"])
tb = (tay(A[:1])[2] + tay(A[1:])[2]) / 2
check("2. khong phai trung binh % cac ngay", abs(r1[0]["oq_pct"] - tb) > 0.5, (r1[0]["oq_pct"], tb))
r3, _ = chay_kho({"FAC01": A}, "DJVN1")
check("2. nha may khong co du lieu kho -> None (di API), khong rong", r3 is None)

# ============================================================ 3. bien
def mot(**kw):
    base = dict(w=480.0, lo=60.0, out=1000.0, df=20.0, im=300.0, nt=0.0)
    base.update(kw)
    return [kho_row("L1", "2026-09-01", base["w"], base["lo"], base["out"], base["df"], base["im"], base["nt"])]


def one(rows, dims=("line",)):
    g, _ = chay_kho({"FAC01": rows}, "FAC01", dims)
    return g[0] if g else None


c = one(mot(w=0.0, lo=0.0))
check("3. work=0 -> OA/OP/OEE None (khong 0)", c and c["oa_pct"] is None and c["op_pct"] is None and c["oee_pct"] is None, c)
c = one(mot(w=100.0, lo=150.0))
check("3. loss>work -> OA am van hien (-50), OP None", c and c["oa_pct"] == -50.0 and c["op_pct"] is None, c)
c = one(mot(out=0.0, df=0.0) + [kho_row("L1", "2026-09-02", 480.0, 0.0, 500.0, 0.0, 400.0)])
check("3. out=0 mot ngay, tong >0 -> OQ tu Σ", c and gan(c["oq_pct"], 100.0), c)
c = one(mot(out=10.0, df=50.0))
check("3. defect>out -> OQ am giu so (-400)", c and c["oq_pct"] == -400.0, c)
c = one(mot(im=0.0))
check("3. ideal 0 -> OP 0 (ideal that 0, khong None)", c and c["op_pct"] == 0.0, c)
c = one(mot(nt=7.0))
check("3. no_tact>0 -> OP None, OEE None", c and c["op_pct"] is None and c["oee_pct"] is None, c)
c = one([kho_row("L1", "2026-09-01", None, 0.0, 1000.0, 0.0, 300.0)])
check("3. work None (khong lich) -> OA None, khong 0", c and c["oa_pct"] is None and c["oee_pct"] is None, c)
# line co mot ngay khong lich + mot ngay co lich: so khop API (cung data)
mix = [kho_row("L1", "2026-09-01", None, 30.0, 1000.0, 10.0, 200.0), kho_row("L1", "2026-09-02", 480.0, 60.0, 500.0, 5.0, 300.0)]
g, _ = chay_kho({"FAC01": mix}, "FAC01")
data_notes.begin()
a = oe.OeeService()._view_oee(api_data(mix), ["line"])
check("3. line thieu lich 1 ngay: kho == API (khong coi nhu 0 khac API)",
      g and all(g[0][k] == a[0][k] for k in ("oa_pct", "op_pct", "oq_pct", "oee_pct", "work_minutes", "loss_minutes")), (g, a))

# chuan_kho truc tiep: rac -> None
def ck(**kw):
    r = {"work_minutes": 480.0, "line_loss_minutes": 60.0}
    r.update(kw)
    return chi_so.chuan_kho([r])[0]["operating_minutes"]


check("4. chuan_kho work/loss binh thuong -> 420", ck() == 420.0)
for ten, v in (("None", None), ("NaN", float("nan")), ("inf", float("inf")), ("-inf", float("-inf")),
               ("bool", True), ("chu rac", "abc"), ("dict", {}), ("rong", "")):
    check("4. chuan_kho loss %s -> None khong 0" % ten, ck(line_loss_minutes=v) is None, ck(line_loss_minutes=v))
    check("4. chuan_kho work %s -> None khong 0" % ten, ck(work_minutes=v) is None, ck(work_minutes=v))
check("4. chuoi '1.234,5' doc dung -> 1234.5 - 60", ck(work_minutes="1.234,5") == 1174.5, ck(work_minutes="1.234,5"))
check("4. so am: work -5 loss 3 -> -8 (khong chan)", ck(work_minutes=-5.0, line_loss_minutes=3.0) == -8.0)
r = {"work_minutes": 1, "loss_minutes": 2}  # da ten chuan (API) -> khong hu
check("4. dong da ten chuan: operating = work - loss", chi_so.chuan_kho([r])[0]["operating_minutes"] == -1.0)
check("4. thieu ca hai cot -> None", chi_so.chuan_kho([{"x": 1}])[0]["operating_minutes"] is None)
check("4. rows None / rong / khong dict", chi_so.chuan_kho(None) == [] and chi_so.chuan_kho([]) == []
      and chi_so.chuan_kho([5, "a"]) == [5, "a"])
src = {"line_loss_minutes": 1.0, "out_qty": 2.0, "defect_qty_manual": 3.0, "work_minutes": 9.0}
before = copy.deepcopy(src)
chi_so.chuan_kho([src])
check("4. khong sua dong goc", src == before)
d = chi_so.chuan_kho([{"line_loss_minutes": 5.0, "loss_minutes": 9.0, "work_minutes": 100.0}])[0]
check("4. trung ten cot (ca kho lan chuan): khong sap, operating ra so", isinstance(d["operating_minutes"], float), d)
check("4. gop() tren dong kho thieu out -> khong gop, khong 0",
      chi_so.gop(chi_so.chuan_kho([{"work_minutes": 480.0, "line_loss_minutes": 0.0}]), "oq")["gop"] is False)

# ============================================================ 5. test hien co khong lui (so voi goc)
import subprocess  # noqa: E402

PYX = sys.executable
HERE = os.path.dirname(os.path.abspath(__file__))
for t in ("test_so_chi_so_chung.py",):
    p = subprocess.run([PYX, os.path.join(HERE, t)], capture_output=True, text=True, encoding="utf-8")
    last = (p.stdout.strip().splitlines() or [""])[-1]
    check("5. %s van DAT (KHO_TEN = { lam hong 'khong literal _TEN = {')" % t, p.returncode == 0, last)
p = subprocess.run([PYX, os.path.join(HERE, "test_b09d4_tester.py")], capture_output=True, text=True, encoding="utf-8")
check("5. test_b09d4_tester van DAT (dot bien tim chuoi r[\"out_qty\"] da doi ten)", p.returncode == 0,
      (p.stdout.strip().splitlines() or [""])[-1])

# ============================================================ 6. dot bien: phai DO
import re  # noqa: E402

_SRC = chi_so.chuan_kho


def dot_bien(ten, ok_do):
    check("6. dot bien %s -> test bat duoc" % ten, ok_do)


def mau_ket_qua():
    rows = mot()
    try:
        g, _ = chay_kho({"FAC01": rows}, "FAC01")
        return g[0] if g else None
    except Exception:  # noqa: BLE001
        return "SAP"


chuan = mau_ket_qua()
for k in list(chi_so.COT_KHO_ANH_XA):
    goc = chi_so.COT_KHO_ANH_XA.pop(k)
    r = mau_ket_qua()
    dot_bien("bo anh xa %s" % k, r == "SAP" or r is None or r != chuan)
    chi_so.COT_KHO_ANH_XA[k] = goc
check("6. khoi phuc COT_KHO_ANH_XA", set(chi_so.COT_KHO_ANH_XA) == {"line_loss_minutes", "out_qty", "defect_qty_manual"})

so_goc = chi_so.so
chi_so.so = lambda v: 0.0 if so_goc(v) is None else so_goc(v)  # None -> 0
try:
    kq = chi_so.chuan_kho([{"work_minutes": None, "line_loss_minutes": 1.0}])[0]["operating_minutes"]
finally:
    chi_so.so = so_goc
dot_bien("None->0 trong chuan_kho", kq is not None and ck(work_minutes=None) is None)


def chuan_hong(rows):
    out = []
    for r in rows:
        d = {chi_so.COT_KHO_ANH_XA.get(k, k): v for k, v in r.items()}
        out.append(d)  # bo operating = work - loss
    return out


chi_so.chuan_kho = chuan_hong
try:
    try:
        g, _ = chay_kho({"FAC01": mot()}, "FAC01")
        r = g[0] if g else None
    except Exception:  # noqa: BLE001
        r = "SAP"
finally:
    chi_so.chuan_kho = _SRC
check("6. dot bien bo operating = work - loss: gop() oee khong con gop duoc",
      chi_so.gop(chuan_hong(mot()), "oee")["gop"] is False and chi_so.gop(_SRC(mot()), "oee")["gop"] is True)
check("6. hoan nguyen chuan_kho", chi_so.chuan_kho is _SRC)

print("%s — %d loi / %d ca" % ("DAT" if not HONG else "HONG", len(HONG), N[0]))
if HONG:
    sys.exit(1)
