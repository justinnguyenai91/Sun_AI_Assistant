"""MUSE-C32: stock_month, stock_period, defect_range phai doc so qua _finite.
Chay: cd Backend && python tests/test_muse_c32.py
Gia _run bang ham async tra (rows, []) — rows la list dict. In DAT/SAI; co SAI thi exit != 0.
Khong can mang/DB/Docker/Groq."""
import asyncio
import math
import os
import sys
from datetime import date
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.adapters import dw_reader as dr

DU = dr.DwUnavailable
COLS = dr.STOCK_PERIOD_NUM
ROWS = []


async def _fake_run(*queries):
    return (ROWS, [])


dr._run = _fake_run


def run_month(v):
    global ROWS
    ROWS = [{"material_code": "M1", "material_name": "Vat", "scope": "S", "unit": "cai", "closing_qty": v}]
    return asyncio.run(dr.stock_month("TMS", "2026-09"))["rows"][0]["closing_qty"]


def run_period(v):
    global ROWS
    r = {"material_code": "M1", "material_name": "Vat", "start_known": True}
    r.update({c: v for c in COLS})
    ROWS = [r]
    return asyncio.run(dr.stock_period("TMS", "2026-09"))["rows"][0]


def run_defect(v):
    global ROWS
    ROWS = [{"date": date(2026, 9, 2), "line_code": "L1", "model_code": "MD", "symptom_code": "S1", "symptom_name": "Loi", "qty": v}]
    return asyncio.run(dr.defect_range("TMS", date(2026, 9, 1), date(2026, 9, 30)))["rows"][0]["qty"]


def old_month(v):
    try:
        return float(v) if v is not None else 0.0
    except (TypeError, ValueError):
        raise DU("closing_qty khong doc duoc")


def old_period(v):
    out = {}
    for c in COLS:
        try:
            out[c] = float(v) if v is not None else 0.0
        except (TypeError, ValueError):
            raise DU("%s khong doc duoc" % c)
        if not math.isfinite(out[c]):
            raise DU("%s khong huu han" % c)
    return out


def old_defect(v):
    try:
        q = float(v) if v is not None else 0.0
    except (TypeError, ValueError):
        raise DU("qty loi khong doc duoc")
    if not math.isfinite(q):
        raise DU("qty loi khong huu han")
    return q


# (nhan, gia tri, ky vong: so, hoac 'UNREAD' / 'NONFIN')
CASES = [
    ("Decimal", Decimal("12.5"), 12.5), ("int", 12, 12.0), ("0", 0, 0.0),
    ("str", "3.25", 3.25), ("None", None, 0.0),
    ("NaN Decimal", Decimal("NaN"), "NONFIN"), ("nan", float("nan"), "NONFIN"),
    ("Inf Decimal", Decimal("Infinity"), "NONFIN"), ("-inf", float("-inf"), "NONFIN"),
    ("1e400", Decimal("1e400"), "NONFIN"),
    ("abc", "abc", "UNREAD"), ("list", [], "UNREAD"),
]
OLD_VALUES = [
    Decimal("12.5"), 12, 0, "3.25", 0.0, -3, "100", Decimal("0"), "0.5", 2.5,
    "-0.75", "1e3", ".5", "5.", "123.456", 7, 10, "0.001", -100, "20",
    "0.25", Decimal("99.99"), 1e308, "999",
]
MSGS = {
    "month": ("closing_qty khong doc duoc", "closing_qty khong huu han"),
    "period": ("%s khong doc duoc" % COLS[0], "%s khong huu han" % COLS[0]),
    "defect": ("qty loi khong doc duoc", "qty loi khong huu han"),
}


def main():
    dat = sai = 0
    for nhan, v, exp in CASES:
        for ten, fn, get in (("month", run_month, lambda o: o), ("period", run_period, lambda o: o[COLS[0]]), ("defect", run_defect, lambda o: o)):
            try:
                got = get(fn(v))
                err = None
            except DU as e:
                got, err = None, str(e)
            except Exception as e:  # noqa: BLE001 - loai loi khac la SAI
                got, err = "EXC:%s" % type(e).__name__, None
            if exp in ("UNREAD", "NONFIN"):
                ok = err == MSGS[ten][0 if exp == "UNREAD" else 1]
            else:
                ok = err is None and got == exp
            if ok:
                dat += 1
            else:
                sai += 1
                print("SAI %s %s %r: got=%r err=%r" % (ten, nhan, v, got, err))
    for ten, fn, old, get in (("month", run_month, old_month, lambda o: o), ("period", run_period, old_period, lambda o: o[COLS[0]]), ("defect", run_defect, old_defect, lambda o: o)):
        for v in OLD_VALUES:
            try:
                got, exp = get(fn(v)), get(old(v))
            except Exception as e:  # noqa: BLE001
                got, exp = "EXC:%s" % type(e).__name__, None
            if got == exp:
                dat += 1
            else:
                sai += 1
                print("SAI old-copy %s %r: got=%r exp=%r" % (ten, v, got, exp))
    print("DAT=%d SAI=%d TONG=%d" % (dat, sai, dat + sai))
    return 0 if sai == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
