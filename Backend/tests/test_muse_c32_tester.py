"""MUSE-C32 tester: so voi dw_reader THAT o goc b486702c (git show), ca phá, va noi goi _read_dw roi ve API.
Chay: cd Backend && python tests/test_muse_c32_tester.py   (khong mang/DB/Docker/Groq)"""
import asyncio, importlib.util, os, subprocess, sys, tempfile
from datetime import date
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.adapters import dw_reader as new

BASE = "b486702c626a7973aeb4bf9581ec92a5bd4a66cd"
DU = new.DwUnavailable
dat = sai = 0


def chk(ok, msg):
    global dat, sai
    if ok:
        dat += 1
    else:
        sai += 1
        print("SAI", msg)


def load_old():
    try:
        src = subprocess.run(["git", "show", BASE + ":Backend/app/adapters/dw_reader.py"], capture_output=True,
                             text=True, check=True, cwd=os.path.dirname(os.path.abspath(__file__))).stdout
    except Exception as e:  # noqa: BLE001
        print("BO QUA so-voi-ban-cu: khong co git show (%s)" % type(e).__name__)
        return None
    d = tempfile.mkdtemp()
    p = os.path.join(d, "dw_reader_old.py")
    with open(p, "w") as f:
        f.write(src)
    spec = importlib.util.spec_from_file_location("app.adapters.dw_reader_old", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    import shutil
    shutil.rmtree(d)
    return m


old = load_old()
ROWS = []


def mk(mod):
    async def _r(*q):
        return (ROWS, [])
    mod._run = _r


mk(new)
if old:
    mk(old)


def rows_for(fn, v):
    if fn == "month":
        return [{"material_code": "M", "material_name": "n", "scope": "s", "unit": "u", "closing_qty": v}]
    if fn == "period":
        r = {"material_code": "M", "material_name": "n", "start_known": True}
        r.update({c: v for c in new.STOCK_PERIOD_NUM})
        return [r]
    return [{"date": date(2026, 9, 2), "line_code": "L", "model_code": "M", "symptom_code": "S", "symptom_name": "x", "qty": v}]


def call(mod, fn, v):
    global ROWS
    ROWS = rows_for(fn, v)
    try:
        if fn == "month":
            return ("ok", asyncio.run(mod.stock_month("TMS", "2026-09")))
        if fn == "period":
            return ("ok", asyncio.run(mod.stock_period("TMS", "2026-09")))
        return ("ok", asyncio.run(mod.defect_range("TMS", date(2026, 9, 1), date(2026, 9, 30))))
    except Exception as e:  # noqa: BLE001
        return ("exc", type(e).__name__, str(e))


FIN = [0, 1, -1, 12, 12.5, Decimal("12.5"), Decimal("0"), Decimal("-0.001"), "3.25", "-7", "1e3", " 5 ", ".5", "5.",
       "0", "007", 1e308, -1e308, 5e-324, Decimal("1E+2"), True, False, 10 ** 20, None, Decimal("123456789.123456789"),
       "1_000", b"5" if False else "9"]
BAD = ["abc", "", "  ", [], {}, (), object(), "1,5", "NaN?", "0x10", 1 + 2j, b"x"]
NONF = [Decimal("NaN"), Decimal("sNaN"), float("nan"), float("inf"), float("-inf"), Decimal("Infinity"),
        Decimal("-Infinity"), Decimal("1e400"), Decimal("-1e400"), "nan", "inf", "-Infinity", "NaN", "1e999"]

if old:
    for fn in ("month", "period", "defect"):
        for v in FIN + BAD:
            a, b = call(new, fn, v), call(old, fn, v)
            chk(a == b, "%s %r: moi=%r cu=%r" % (fn, v, a, b))
        # chi khac biet cho phep: month + non-finite
        for v in NONF:
            a, b = call(new, fn, v), call(old, fn, v)
            if fn == "month":
                chk(a[0] == "exc" and a[1] == "DwUnavailable" and ("huu han" in a[2] or (repr(v) == "Decimal('sNaN')" and "doc duoc" in a[2])), "month nonfinite %r moi=%r" % (v, a))
            else:
                chk(a == b and a[0] == "exc" and a[1] == "DwUnavailable", "%s nonfinite %r moi=%r cu=%r" % (fn, v, a, b))

# ca pha: nhieu dong (dong sau xau), cot period chi mot cot NaN, dong rong, None het
for fn in ("month", "period", "defect"):
    ROWS = []
    r = call(new, fn, 1)
    chk(r[0] == "ok", "%s ok co dong" % fn)
ROWS = rows_for("month", 1) + rows_for("month", Decimal("NaN"))
r = None
try:
    asyncio.run(new.stock_month("TMS", "2026-09"))
except DU:
    r = "DU"
chk(r == "DU", "month dong thu 2 NaN phai ne DU (khong tra dong 1 nua so)")
for c in new.STOCK_PERIOD_NUM:
    row = rows_for("period", 1)[0]
    row[c] = Decimal("NaN")
    ROWS = [row]
    try:
        asyncio.run(new.stock_period("TMS", "2026-09")); r = "ok"
    except DU as e:
        r = str(e)
    chk(r == "%s khong huu han" % c, "period cot %s NaN -> %r" % (c, r))
ROWS = []
asyncio.run(new.stock_month("TMS", "2026-09"))
chk(asyncio.run(new.stock_month("TMS", "2026-09"))["rows"] == [], "month rong")
chk(asyncio.run(new.stock_period("TMS", "2026-09"))["rows"] == [], "period rong")
chk(asyncio.run(new.defect_range("TMS", date(2026, 9, 1), date(2026, 9, 2)))["rows"] == [], "defect rong")

# noi goi: SupplyService._read_dw bat DwUnavailable moi cua stock_month -> None (roi ve API)
from app.adapters.supply_service import SupplyService


async def per(f, m):
    return {"start_vn": "a", "end_vn": "b"}


for v in NONF:
    ROWS = rows_for("month", v)
    got = asyncio.run(SupplyService._read_dw("TMS", "2026-09", None, per))
    chk(got is None, "_read_dw stock_month %r phai None, duoc %r" % (v, got))
ROWS = rows_for("month", Decimal("5"))
got = asyncio.run(SupplyService._read_dw("TMS", "2026-09", None, per))
chk(got is not None and got[1]["rows"][0]["closing_qty"] == 5.0, "_read_dw so tot van tra du lieu")
for v in NONF[:4]:
    ROWS = rows_for("period", v)
    chk(asyncio.run(SupplyService._read_dw("TMS", "2026-09", new.stock_period, per)) is None, "_read_dw period %r" % (v,))
    ROWS = rows_for("defect", v)
    chk(asyncio.run(SupplyService._read_dw("TMS", "2026-09", lambda c, m: new.defect_range(c, date(2026, 9, 1), date(2026, 9, 30)), per)) is None, "_read_dw defect %r" % (v,))

print("DAT=%d SAI=%d" % (dat, sai))
sys.exit(1 if sai else 0)
