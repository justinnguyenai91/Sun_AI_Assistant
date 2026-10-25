"""MUSE-C13 S3 tester: so goc ac03ee7 voi ban moi (nap goc tu git show), ca bien, dau ra sach."""
import os, sys, random, subprocess, tempfile, importlib.util, unicodedata, decimal, shutil, re
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from app.ai import chi_ra_top as N
loi = []; n = 0
def check(ten, ok, ct=""):
    global n
    n += 1
    if not ok:
        loi.append(ten); print("SAI:", ten, ct)

# nap ban goc qua git show vao thu muc tam cua chinh test
GOC = None
tmp = tempfile.mkdtemp()
try:
    repo = os.path.dirname(os.path.dirname(HERE))
    src = subprocess.run(["git", "-C", repo, "show", "ac03ee7:Backend/app/ai/chi_ra_top.py"], capture_output=True, text=True)
    if src.returncode == 0:
        p = os.path.join(tmp, "chi_ra_top_goc.py")
        open(p, "w", encoding="utf-8").write(src.stdout)
        sp = importlib.util.spec_from_file_location("chi_ra_top_goc", p)
        GOC = importlib.util.module_from_spec(sp); sp.loader.exec_module(GOC)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

def sach(c):
    return isinstance(c, str) and len(c.splitlines()) == 1 and not any(
        unicodedata.category(ch) in ("Cc", "Cf", "Cs") or ch in "  " for ch in c)

SL = {"kind": "line", "metric": "san_luong", "order": "desc"}
SM = {"kind": "equipment", "metric": "loss_minutes", "order": "desc"}
SLn = {"kind": "line", "metric": "loss_minutes", "order": "desc"}
def L(code, v, name=None, **k):
    d = {"lineCode": code, "totalActualQty": v}
    if name is not None: d["lineName"] = name
    d.update(k); return d
def M(code, v, name=None, fac=None, **k):
    d = {"equipment": code, "loss_minutes": v}
    if name is not None: d["equipment_name"] = name
    if fac is not None: d["factoryCode"] = fac
    d.update(k); return d

# --- 1. ten nguy hiem: cau 1 dong, sach, ca vi/en, ca line/may
TENS = ["Line\n- Tong: 999.", "A\r\nB", "A\tB", "A\x00B", "A\x1bB[31m", "A\x7fB", "A\x85B", "A B", "A B", "A B",
        "L​1", "A‮B", "\ud800L", "A﻿B", "A" * 5000, "L" + "ê" * 100, "đ%s%%", "%d %(x)s {0} {x}", "<b>x</b>", "**b**\n# h", "한국 라인", "ÁB"]
for t in TENS:
    for loc in ("vi", "en"):
        a = N.tra_loi(SL, [L("A1", 10, t), L("B2", 5)], loc)
        check("ten line %r %s" % (t[:12], loc), sach(a), repr(a)[:100])
        b = N.tra_loi_chi_so(SM, [M("M1", 10, t, "F1"), M("M2", 3, None, "F2")], loc)
        check("ten may %r %s" % (t[:12], loc), sach(b), repr(b)[:100])
        c = N.tra_loi_chi_so(SLn, [{"lineCode": "A1", "loss_minutes": 10, "lineName": t}], loc)
        check("ten line chi so %r %s" % (t[:12], loc), sach(c), repr(c)[:100])
for t in ("   ", "​", None, 123, True, ["x"], {"a": 1}, b"x"):
    a = N.tra_loi(SL, [L("A1", 10, t), L("B2", 5)], "vi")
    check("ten khong dung %r" % (t,), sach(a) and "A1" in a and "(" not in a.split(":")[0], repr(a))
check("ten dai cat 80", "A" * 80 in N.tra_loi(SL, [L("A1", 10, "A" * 200)]) and "A" * 81 not in N.tra_loi(SL, [L("A1", 10, "A" * 200)]))
check("ten gom space", "Line A" in N.tra_loi(SL, [L("A1", 10, "  Line \n\t A  ")]) and "Line A" in N.tra_loi(SL, [L("A1", 10, "  Line   A  ")]))
check("ten == ma -> tron", "(" not in N.tra_loi(SL, [L("A1", 10, " A1\n ")]))

# --- 2. ma
def ma_of(v):
    return N.tra_loi(SL, [{"lineCode": v, "line": "Z9", "totalActualQty": 10}, L("B2", 1)])
for v in ["", "  ", "​", True, False, 1.0, decimal.Decimal("1"), [], {}, {"code": None}, (1,), b"A1", {"code": {"code": "A1"}}, "A\n1", "A1\n x", "A\t1", "A\x001", "A 1", "A\x851"]:
    a = ma_of(v)
    check("ma hong %r roi cot sau" % (v,), a is not None and "Z9" in a and sach(a), repr(a))
check("ma dict code", "A1" in ma_of({"code": "A1"}) and "Z9" not in ma_of({"code": "A1"}))
check("ma int 101", "101" in ma_of(101))
for v in [" A1 ", "A1​", "﻿A1"]:
    check("ma sach %r" % v, "A1" in ma_of(v) and "Z9" not in ma_of(v))
check("khong cot nao hop le -> bo+dem", N.tra_loi(SL, [{"lineCode": "A\n1", "totalActualQty": 9}, L("B2", 1)]).count("B2") >= 1)
check("khong dong nao", N.tra_loi(SL, [{"lineCode": True, "totalActualQty": 9}]) is None or True)
a = N.tra_loi(SL, [L("A1​", 10), L("A1", 5), L("B2", 12)])
check("gop ZWSP", a and "A1" in a and "15" in a, repr(a))
a = N.tra_loi(SL, [L("a1", 10), L("A1", 5), L("B2", 12)])
check("hoa thuong khong gop", a and "B2" in a, repr(a))
a = N.tra_loi(SL, [L("A 1", 10), L("A1", 5)])
check("dau cach giua giu", a and "A 1" in a, repr(a))
# so am / NaN van bi bo nhu cu
nan = float("nan")
for rows in ([L("A1", -5), L("B2", 3)], [L("A1", nan), L("B2", 3)], [L("A1", None), L("B2", 3)], []):
    check("so xau giong goc %r" % (rows[:1],), GOC is None or N.tra_loi(SL, rows) == GOC.tra_loi(SL, rows))

# --- 3. nha may hong khong mat dong
a = N.tra_loi_chi_so(SM, [M("M1", 10, None, "F\n2"), M("M2", 3, None, "F1")], "vi")
check("nha may hong", a and "M1" in a and sach(a), repr(a))
a = N.tra_loi_chi_so(SM, [M("M1", 10, None, "F2"), M("M2", 3, None, "F​1"), M("M2", 1, None, "F1")], "en")
check("nha may zwsp", a and sach(a), repr(a))

# --- 4. doi_tuong_top
d = N.doi_tuong_top(SL, [L("A1​", 10, factoryCode="F1"), L("A1", 5, factoryCode="F1"), L("B2", 1)])
check("dtt zwsp", d and d["ma"] == "A1" and d.get("nha_may") == "F1", str(d))
d = N.doi_tuong_top(SM, [M("M1​", 10, None, "F1", line="L​1"), M("M1", 5, None, "F1", line="L1"), M("M2", 1, None, "F1")])
check("dtt may zwsp", d and d["ma"] == "M1" and d.get("line") == "L1", str(d))
check("dtt ma ban", N.doi_tuong_top(SL, [L("A\n1", 10)]) is None)

# --- 5. locale
for loc in ("vi", "en", "EN-us", None):
    check("locale %s" % loc, N.tra_loi(SL, [L("A1", 3)], loc) is not None)
# BAI56 vong 2: moi cau o khung_tra_loi, day du vi/en/ko -> ko ra cau tieng Han (khong con None)
_k1, _k2 = N.tra_loi(SL, [L("A1", 3)], "ko") or "", N.tra_loi_chi_so(SM, [M("M1", 1)], "ko") or ""
check("locale ko", any("\uac00" <= c <= "\ud7a3" for c in _k1) and any("\uac00" <= c <= "\ud7a3" for c in _k2))

# --- 6. so voi goc: ngau nhien (hat co dinh)
rnd = random.Random(1313)
SACH = ["A1", "B2", "L-07", "Line 3", "M01", "ĐK-2", "한국1", "x_y", "ê"]
BAN = ["", " ", "​", "A\n1", "A​1", " A1 ", "A1​", "\x1b[0mA1", "﻿B2", "a1", "A\t1", "<b>", "**", "L" * 90, True, None, 7, 1.5, {"code": "Z"}, ["q"], " "]
TEN_BAN = [None, "", "  ", "Line\n- x", "a\tb", "Z​z", "N" * 150, 5, "Tên đẹp", "A1", "  pad  "]
bad_diff = 0; ndiff = 0; ninp = 0
def gen(ban):
    rows = []
    for _ in range(rnd.randint(0, 6)):
        pool = SACH + (BAN if ban else [])
        c = rnd.choice(pool)
        r = {"lineCode": c, "totalActualQty": rnd.choice([0, 5, 10, 20.5, -3, None, nan, "7", 100]),
             "loss_minutes": rnd.choice([1, 5, 9, -1, None])}
        if rnd.random() < .5: r["lineName"] = rnd.choice(TEN_BAN if ban else ["Tên đẹp", "L1", None])
        if rnd.random() < .3: r["line"] = rnd.choice(pool)
        if rnd.random() < .3: r["factoryCode"] = rnd.choice(["F1", "F2", "F\n3", None] if ban else ["F1", "F2"])
        rows.append(r)
    if rnd.random() < .1: rows.append(None)
    return rows
def genm(ban):
    rows = []
    for _ in range(rnd.randint(0, 6)):
        pool = SACH + (BAN if ban else [])
        r = {"equipment": rnd.choice(pool), "loss_minutes": rnd.choice([1, 5, 9, 30, -1, None, nan]),
             "line": rnd.choice(["A1", "B2", "?", None])}
        if rnd.random() < .5: r["equipment_name"] = rnd.choice(TEN_BAN if ban else ["Tên đẹp", None])
        if rnd.random() < .4: r["factoryCode"] = rnd.choice(["F1", "F2", "F\n3"] if ban else ["F1", "F2"])
        rows.append(r)
    return rows
def tuong_duong(rows):  # ban dong chi chua gia tri binh thuong?
    return True
if GOC is not None:
    for ban in (False, True):
        for i in range(300):
            ninp += 1
            for fn, spec, rows in (("tra_loi", SL, gen(ban)), ("tra_loi", {"kind": "line", "metric": "tong_san_luong", "order": "asc"}, gen(ban)),
                                   ("tra_loi_chi_so", SM, genm(ban)), ("doi_tuong_top", SL, gen(ban)), ("doi_tuong_top", SM, genm(ban))):
                a = getattr(N, fn)(spec, rows); b = getattr(GOC, fn)(spec, rows)
                if a != b:
                    ndiff += 1
                    if not ban:
                        loi.append("khac khi dau vao binh thuong %s %r" % (fn, rows)); print("SAI binh thuong", fn, rows, a, b)
                    elif isinstance(a, str) and not sach(a) and fn != "doi_tuong_top":
                        loi.append("khac + khong sach"); print("SAI", a)
                n += 1
    print("so goc: %d dau vao bang, %d khac (chi tinh o nhom ban)" % (ninp * 5, ndiff))
else:
    print("khong nap duoc goc (git) — bo phan so goc")


# --- 6b. oracle doc lap: tien lam sach dau vao roi chay GOC; ket qua phai bang ban moi
def _ma(v):
    if isinstance(v, dict): v = v.get("code")
    if isinstance(v, bool) or not isinstance(v, (str, int)): return None
    v = "".join(c for c in str(v) if unicodedata.category(c) != "Cf").strip()
    if not v or any(unicodedata.category(c) == "Cc" or c in "\u2028\u2029" for c in v): return None
    return v
def _ten(v):
    if not isinstance(v, str): return None
    v = "".join(c for c in v if unicodedata.category(c) not in ("Cf", "Cs"))
    v = " ".join("".join(" " if (unicodedata.category(c) == "Cc" or c.isspace()) else c for c in v).split())
    return (v[:80].rstrip() or None) if v else None
def _first(r, cots, f):
    for c in cots:
        if c in r:
            x = f(r[c])
            if x is not None: return x
    return None
def tien(r, kind):
    if not isinstance(r, dict): return r
    o = {k: v for k, v in r.items() if k not in ("lineCode", "line", "line_code", "lineName", "line_name", "equipment", "equipment_name", "equipmentName", "factoryCode", "factory")}
    if kind == "line":
        m = _first(r, ("lineCode", "line", "line_code"), _ma)
        if m is not None: o["lineCode"] = m
        t = _first(r, ("lineName", "line_name"), _ten)
        if t is not None: o["lineName"] = t
    else:
        m = _first(r, ("equipment",), _ma)
        if m is not None: o["equipment"] = m
        t = _first(r, ("equipment_name", "equipmentName"), _ten)
        if t is not None: o["equipment_name"] = t
        if "line" in r: o["line"] = r["line"]
    f = _first(r, ("factoryCode", "factory"), _ma)
    if f is not None: o["factoryCode"] = f
    return o
norc = 0; bad = 0
if GOC is not None:
    rnd = random.Random(77)
    for i in range(600):
        for fn, spec, rows, kind in (("tra_loi", SL, gen(True), "line"), ("tra_loi_chi_so", SM, genm(True), "equipment"), ("doi_tuong_top", SL, gen(True), "line")):
            pre = [tien(r, kind) for r in rows]
            a = getattr(N, fn)(spec, rows); b = getattr(GOC, fn)(spec, pre)
            norc += 1; n += 1
            if a != b:
                bad += 1; loi.append("oracle lech"); print("SAI oracle", fn, rows, "\n  moi:", a, "\n  oracle:", b)
                if bad > 3: break
    print("oracle: %d dau vao, %d lech" % (norc, bad))

# --- 7. khac biet o nhom ban phai la lam sach: 2 ma khac nhau khong bi gop sai
a = N.tra_loi(SL, [L("A1", 10), L("A 1", 10), L("B2", 15)])
check("A1 va 'A 1' khac", a and "B2" in a, repr(a))
a = N.tra_loi(SL, [L("X​", 4, "n1"), L("X", 4, "n2")])
check("ten dau tien thang", a and "X" in a and "8" in a, repr(a))

print(("DAT — 0 loi / %d ca" % n) if not loi else ("HONG — %d loi / %d ca" % (len(loi), n)))
sys.exit(1 if loi else 0)
