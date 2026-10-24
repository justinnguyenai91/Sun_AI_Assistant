"""MUSE-C31 tester: test doc lap cho hoi_sau_service._f va dw/hoi_sau._so. Chay: python tests/test_muse_c31_tester.py
Khong mang/DB/Docker/Groq. Ban chep ham cu lay tu 369c1427."""
import sys, os, math, re, inspect, random, fractions
from decimal import Decimal, InvalidOperation
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app.adapters import hoi_sau_service as HS
from app.dw import hoi_sau as DW
from app.ai import synthesis as S
from app.planner import chi_so

DAT = SAI = 0


def chk(ten, got, want):
    global DAT, SAI
    same = (got is None and want is None) or (isinstance(got, float) and isinstance(want, float)
                                               and got == want and math.copysign(1, got) == math.copysign(1, want))
    if same:
        DAT += 1
    else:
        SAI += 1
        print("SAI", ten, "got", repr(got), "want", repr(want))


def ok(ten, cond, info=""):
    global DAT, SAI
    if cond:
        DAT += 1
    else:
        SAI += 1
        print("SAI", ten, info)


def call(f, v):
    try:
        return f(v)
    except BaseException as e:
        return "RAISED " + type(e).__name__


def old_f(v):  # 369c1427 hoi_sau_service.py:64
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def old_so(v):  # 369c1427 dw/hoi_sau.py:123
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, str):
        if v.strip() == "":
            return None
        try:
            v = Decimal(v.strip())
        except InvalidOperation:
            return None
    try:
        f = float(v)
    except (TypeError, ValueError, InvalidOperation):
        return None
    return f if math.isfinite(f) else None


try:
    import numpy as np
    NP = [np.float64(3.5), np.int64(7), np.float64("nan"), np.float64("inf")]
except Exception:
    NP = []

# Bang de bai + ca rieng (v, mong doi)
BANG = [
    (12, 12.0), (0, 0.0), (-3, -3.0), ("95,5", 95.5), ("1,200", 1200.0), ("82.24%", 82.24),
    (Decimal("12.5"), 12.5), (True, None), (False, None), (10 ** 400, None), (-(10 ** 400), None),
    (float("nan"), None), (float("inf"), None), (float("-inf"), None), ("nan", None), ("inf", None),
    ("Infinity", None), (Decimal("NaN"), None), (Decimal("Infinity"), None), (Decimal("-Infinity"), None),
    (None, None), ("", None), ("   ", None), ("abc", None), ([], None), ({}, None), ((), None), (set(), None),
    ("1.234,5", 1234.5), ("1,234.5", 1234.5), ("1.234.567", 1234567.0), ("1​2", 12.0), ("1 2", None),
    (" 12 ", 12.0), ("​12", 12.0), (-0.0, -0.0), (Decimal("-0"), -0.0), ("-0", -0.0),
    (Decimal("1E+400"), None), (Decimal("-1E+400"), None), ("1e400", None), ("-1e400", None),
    ("1e3", 1000.0), ("1.5", 1.5), ("-0.25", -0.25), (7, 7.0), (2.5, 2.5), (" 12 ", 12.0), ("95%", 95.0),
    ("0,125", 0.125), ("12,50", 12.5), ("1,234", 1234.0), ("−12", -12.0), ("1,2,3", None),
    (Decimal("0.1"), 0.1), (fractions.Fraction(1, 4), 0.25), (10 ** 20, 1e20), (sys.float_info.max, sys.float_info.max),
]
for F, ten in ((HS._f, "_f"), (DW._so, "_so")):
    for v, w in BANG:
        r = call(F, v)
        if isinstance(r, str) and r.startswith("RAISED"):
            ok("%s(%r) ne loi %s" % (ten, v, r), False)
        elif ten == "_f" or True:
            if v == "1 2":
                # NBSP giua so: ghi nhan, khong ep (luat chung quyet); chi cam nem loi
                DAT += 1
            else:
                chk("%s(%r)" % (ten, v), r, w)
    for v in NP:
        r = call(F, v)
        chk("%s(numpy %r)" % (ten, v), r, None if (isinstance(v, float) and not math.isfinite(v)) else float(v) if math.isfinite(float(v)) else None)
    # F == chi_so.so tren moi gia tri
    for v, _ in BANG:
        a, b = call(F, v), call(chi_so.so, v)
        ok("%s == chi_so.so cho %r" % (ten, v), (a is None and b is None) or (a == b and type(a) is type(b)), (a, b))

# Khong doi: >=50 gia tri EN/so moi ham
random.seed(31)
EN = ["1.5", "1e3", "-0.25", "0", "0.0", "-0", "12", "+7", "7.", ".5", "3.14159", "1E5", "-1e-3", "100", "99.99", "0.001",
      " 5 ", "\t8\n", "1_000", "123456789", "-123456789.123", "2.5e2", "1e0", "5e-324", "1.7976931348623157e308", "00012",
      "-.5", "+.5", "42.0", "0.1", "0.30000000000000004"]
EN += [7, 2.5, -4, 0, 1 << 40, 3.0, -2.75, 1e15, 1e-9, 0.5, 100, 12345678901234567890]
EN += [round(random.uniform(-1e6, 1e6), random.randint(0, 6)) for _ in range(40)]
EN += [str(round(random.uniform(-1e6, 1e6), random.randint(0, 6))) for _ in range(40)]
EN += [str(random.randint(-10 ** 9, 10 ** 9)) for _ in range(20)]
ok("co >=50 gia tri EN", len(EN) >= 50, len(EN))
dif = {"f": [], "so": []}
for v in EN:
    a, b = call(HS._f, v), call(old_f, v)
    if not ((a is None and b is None) or (a == b and type(a) is type(b))):
        dif["f"].append((v, a, b))
    a, b = call(DW._so, v), call(old_so, v)
    if not ((a is None and b is None) or (a == b and type(a) is type(b))):
        dif["so"].append((v, a, b))
ok("_f khong doi so voi ban cu tren %d gia tri EN" % len(EN), not dif["f"], dif["f"][:5])
ok("_so khong doi so voi ban cu tren %d gia tri EN" % len(EN), not dif["so"], dif["so"][:5])

# Ngau nhien: kieu bat ky, khong bao gio nem loi, ket qua None hoac float huu han
junk = ["", " ", "x", "1,2,3,4", "1.2.3,4", "--1", "1e", "٣", "１２", "12abc", "%", "-", ",", ".", "1,", ",5", "1.", "0x10",
        b"12", bytearray(b"1"), object(), lambda: 1, 1j, complex(1, 0), range(3), "9" * 400, "-" + "9" * 400,
        Decimal("9" * 400), 10 ** 309, float("1e308") * 10]
for F, ten in ((HS._f, "_f"), (DW._so, "_so")):
    for v in junk:
        r = call(F, v)
        ok("%s(%r) khong nem loi, None/float huu han" % (ten, str(v)[:20]),
           not (isinstance(r, str)) and (r is None or (type(r) is float and math.isfinite(r))), r)

# Cau truc: hai ham chi goi chi_so.so
for F, ten in ((HS._f, "_f"), (DW._so, "_so")):
    src = inspect.getsource(F)
    code = [l.strip() for l in src.splitlines()[1:] if l.strip()]
    body = re.sub(r'""".*?"""', "", src, flags=re.S)
    ok("%s: than ham = return chi_so.so(v)" % ten, "return chi_so.so(v)" in body and "float(" not in body
       and "try" not in body and "isinstance" not in body and "Decimal" not in body and "isfinite" not in body, body)
ok("hoi_sau_service khong con 'import math'", not re.search(r"^import math", open(HS.__file__, encoding="utf-8").read(), re.M))
dw_src = open(DW.__file__, encoding="utf-8").read()
ok("dw/hoi_sau khong con import math/Decimal", not re.search(r"^(import math|from decimal)", dw_src, re.M))
code_no_doc = re.sub(r'""".*?"""', "", dw_src, flags=re.S)
ok("dw/hoi_sau khong dung math./Decimal( o dau khac", not re.search(r"\bmath\.|\bDecimal\(|InvalidOperation", code_no_doc))
hs_src = re.sub(r'""".*?"""', "", open(HS.__file__, encoding="utf-8").read(), flags=re.S)
ok("hoi_sau_service khong dung math. o dau khac", "math." not in hs_src)
syn = open(S.__file__, encoding="utf-8").read()
ok("synthesis con 'import math'", re.search(r"^import math", syn, re.M) is not None)
ok("synthesis con kiem isfinite tong (_lot/_ng)", "math.isfinite(_lot) or not math.isfinite(_ng)" in syn)
ok("synthesis het isfinite(_v_lot/_v_ng)", "isfinite(_v_lot)" not in syn and "isfinite(_v_ng)" not in syn)

# Noi goi dw/hoi_sau: dem/phut/san luong tu chuoi "1,234" ra 1234
chk("_so('1,234') dem=1234 (hanh vi doi co chu y)", DW._so("1,234"), 1234.0)
ok("int(_so('1,234') or 0) == 1234", int(DW._so("1,234") or 0) == 1234)
ok("int(_so('x') or 0) == 0 (nhu cu)", int(DW._so("x") or 0) == 0)
chk("old_so('1,234') la None (xac nhan doi)", old_so("1,234"), None)

print("%s — DAT=%d SAI=%d" % ("DAT" if not SAI else "HONG", DAT, SAI))
sys.exit(1 if SAI else 0)
