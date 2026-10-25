"""MUSE-C30: synthesis._num va oee_service._num phai doc so qua chi_so.so.
Chay: cd Backend && python tests/test_muse_c30.py
In so ca DAT/SAI; co SAI thi exit code != 0. Khong can mang/DB/Docker/Groq."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.planner import chi_so
from app.ai.synthesis import _num as syn_num
from app.adapters.oee_service import _num as oee_num


def old_syn(v):
    """Ban chep ham synthesis._num CU (truoc MUSE-C30), de so sanh chuoi EN."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        return chi_so.so_bang(v)
    return None


# (nhan, dau vao, ky vong synthesis, ky vong oee)
CASES = [
    ("so duong", 12, 12.0, 12.0),
    ("so duong", 12.0, 12.0, 12.0),
    ("so duong", "12", 12.0, 12.0),
    ("so duong", 7, 7.0, 7.0),
    ("so 0", 0, 0.0, None),
    ("so 0", 0.0, 0.0, None),
    ("so 0", "0", 0.0, None),
    ("so 0", "0.0", 0.0, None),
    ("so am", -3, -3.0, None),
    ("so am", -3.5, -3.5, None),
    ("so am", "-3", -3.0, None),
    ("thap phan VN", "95,5", 95.5, 95.5),
    ("thap phan VN", "95,50", 95.5, 95.5),
    ("thap phan VN", "0,125", 0.125, 0.125),
    ("nghin EN", "1,200", 1200.0, 1200.0),
    ("nghin EN", "1,234", 1234.0, 1234.0),
    ("nghin EN", "12,000", 12000.0, 12000.0),
    ("phan tram", "82.24%", 82.24, 82.24),
    ("phan tram", "95%", 95.0, 95.0),
    ("phan tram", "50.5%", 50.5, 50.5),
    ("bool", True, None, None),
    ("bool", False, None, None),
    ("so cuc lon", 10 ** 400, None, None),
    ("so cuc lon", -(10 ** 400), None, None),
    ("so cuc lon", 10 ** 100, 1e100, 1e100),
    ("nan/inf", float("nan"), None, None),
    ("nan/inf", float("inf"), None, None),
    ("nan/inf", float("-inf"), None, None),
    ("nan/inf", "nan", None, None),
    ("nan/inf", "inf", None, None),
    ("nan/inf", "-inf", None, None),
    ("rac", None, None, None),
    ("rac", "", None, None),
    ("rac", "abc", None, None),
    ("rac", [], None, None),
    ("rac", {}, None, None),
    ("rac", "1,2,3", None, None),
    ("rac", "12a", None, None),
]

OLD_STRINGS = [
    "1.5", "1e3", "1,234", "0.5", "-2.25", "+3", "1,000", "12,345",
    "100", "0", "99.99", "1e-3", ".5", "5.", "123.456", "2",
    "10", "0.001", "-0.75", "1,200", "9,999", "3.14159", "20", "0.25",
]


def main():
    dat = sai = 0
    for nhan, v, exp_s, exp_o in CASES:
        for ten, fn, exp in (("synthesis", syn_num, exp_s), ("oee", oee_num, exp_o)):
            try:
                got = fn(v)
            except Exception as e:  # noqa: BLE001 - nem loi la SAI, ke ca 10**400
                got = "EXC:%s" % type(e).__name__
            ok = got is None if exp is None else (got == exp and not isinstance(got, bool))
            if ok:
                dat += 1
            else:
                sai += 1
                print("SAI %s %s %r: got=%r exp=%r" % (ten, nhan, v, got, exp))
    for s in OLD_STRINGS:
        try:
            got, exp = syn_num(s), old_syn(s)
        except Exception as e:  # noqa: BLE001
            got, exp = "EXC:%s" % type(e).__name__, old_syn(s)
        if got == exp:
            dat += 1
        else:
            sai += 1
            print("SAI old-copy %r: got=%r exp=%r" % (s, got, exp))
    print("DAT=%d SAI=%d TONG=%d" % (dat, sai, dat + sai))
    return 0 if sai == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
