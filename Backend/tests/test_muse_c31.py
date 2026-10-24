"""MUSE-C31: hoi_sau_service._f va dw/hoi_sau._so phai doc so qua chi_so.so.
Chay: cd Backend && python tests/test_muse_c31.py
In so ca DAT/SAI; co SAI thi exit code != 0. Khong can mang/DB/Docker/Groq."""
import os
import sys
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.adapters.hoi_sau_service import _f
from app.dw.hoi_sau import _so


def old_f(v):
    """Ban chep hoi_sau_service._f CU."""
    import math
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def old_so(v):
    """Ban chep dw/hoi_sau._so CU (chuoi qua Decimal)."""
    import math
    from decimal import Decimal as _D, InvalidOperation
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, str):
        if v.strip() == "":
            return None
        try:
            v = _D(v.strip())
        except InvalidOperation:
            return None
    try:
        f = float(v)
    except (TypeError, ValueError, InvalidOperation):
        return None
    return f if math.isfinite(f) else None


# (nhan, dau vao, ky vong) — ap dung cho ca _f va _so
CASES = [
    ("so duong", 12, 12.0),
    ("so duong", 12.0, 12.0),
    ("so 0", 0, 0.0),
    ("so 0", "0", 0.0),
    ("so am", -3, -3.0),
    ("so am", -3.5, -3.5),
    ("thap phan VN", "95,5", 95.5),
    ("nghin EN", "1,200", 1200.0),
    ("nghin EN", "1,234", 1234.0),
    ("phan tram", "82.24%", 82.24),
    ("phan tram", "95%", 95.0),
    ("Decimal", Decimal("12.5"), 12.5),
    ("Decimal", Decimal("0"), 0.0),
    ("bool", True, None),
    ("bool", False, None),
    ("so cuc lon", 10 ** 400, None),
    ("so cuc lon", -(10 ** 400), None),
    ("nan/inf", float("nan"), None),
    ("nan/inf", float("inf"), None),
    ("nan/inf", float("-inf"), None),
    ("nan/inf", "nan", None),
    ("nan/inf", "inf", None),
    ("nan/inf", Decimal("NaN"), None),
    ("nan/inf", Decimal("Infinity"), None),
    ("rac", None, None),
    ("rac", "", None),
    ("rac", "   ", None),
    ("rac", "abc", None),
    ("rac", [], None),
    ("rac", {}, None),
]

# Chi nhung gia tri ban cu doc duoc (khong co dau phay VN/nghin EN doi hanh vi o _so)
OLD_VALUES = [
    "1.5", "1e3", "-0.25", 7, 2.5, 0, 12, "12", "0.5", "-2.25",
    "+3", "100", "99.99", "1e-3", ".5", "5.", "123.456", "2",
    "10", "0.001", "-0.75", "20", "0.25", "-100",
]


def main():
    dat = sai = 0
    for nhan, v, exp in CASES:
        for ten, fn in (("_f", _f), ("_so", _so)):
            try:
                got = fn(v)
            except Exception as e:  # noqa: BLE001 - nem loi la SAI
                got = "EXC:%s" % type(e).__name__
            ok = got is None if exp is None else (got == exp and not isinstance(got, bool))
            if ok:
                dat += 1
            else:
                sai += 1
                print("SAI %s %s %r: got=%r exp=%r" % (ten, nhan, v, got, exp))
    for ten, fn, old in (("_f", _f, old_f), ("_so", _so, old_so)):
        for v in OLD_VALUES:
            try:
                got, exp = fn(v), old(v)
            except Exception as e:  # noqa: BLE001
                got, exp = "EXC:%s" % type(e).__name__, old(v)
            if got == exp:
                dat += 1
            else:
                sai += 1
                print("SAI old-copy %s %r: got=%r exp=%r" % (ten, v, got, exp))
    print("DAT=%d SAI=%d TONG=%d" % (dat, sai, dat + sai))
    return 0 if sai == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
