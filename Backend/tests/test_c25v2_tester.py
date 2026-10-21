# -*- coding: utf-8 -*-
"""MUSE-C25 v2 tester: 3 loi vong 1 + ca pha theo lop (thuan, 0 Groq/MES). Ban cu: git show f742c46 -> mktemp."""
import ast
import itertools
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
from app.planner import nhieu_line as nl  # noqa: E402
from app.planner import nhieu_line_noi as nn  # noqa: E402

fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("  SAI:", name, str(info)[:300])


def lay_ham(src, ten, mod):
    for n in ast.parse(src).body:
        if isinstance(n, ast.FunctionDef) and n.name == ten:
            ns = dict(vars(mod))
            exec(compile(ast.Module([n], []), "<c25v2>", "exec"), ns)
            return ns[ten]
    raise KeyError(ten)


tmp = tempfile.mkdtemp()
try:
    repo = os.path.abspath(os.path.join(BACKEND, ".."))
    def cu(duong):
        return subprocess.check_output(["git", "-C", repo, "show", "f742c46:" + duong]).decode("utf-8")
    cu_cau = lay_ham(cu("Backend/app/planner/nhieu_line_noi.py"), "_cau_hoi", nn)
    cu_gc = lay_ham(cu("Backend/app/planner/nhieu_line.py"), "ghi_chu_khong_dong", nl)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

VALS = ["", 0, False, [], None, {}, 5, "x" * 10000, "ABC", True, 3.5]
LYS = ["ghep_gach", "nhieu_pk", "khac", None, [1], {"a": 1}, {1, 2}, b"xx", (1, 2), ["a", ["b"]], 7]
for vi in (True, False):
    for mg, ma, ly in itertools.product(VALS, [None, "", "L1", "L2", 9], LYS):
        h = {"ma_go": mg, "ly_do": ly, "ids": [1, 2]}
        if ma is not None:
            h["ma"] = ma
        tag = "mg=%r ma=%r ly=%r" % (mg, ma, str(ly)[:20])
        try:
            r = nn._cau_hoi([h], "FAC01", vi)
            check("khong van " + tag, isinstance(r, str))
        except Exception as e:
            check("khong van " + tag, False, repr(e))
            continue
        # ma_go falsy -> roi ve ma, nhu ham cu (dau vao hop le: ly la chuoi/None)
        if isinstance(ly, (str, type(None))):
            try:
                check("y he cu " + tag, r == cu_cau([h], "FAC01", vi), (r, cu_cau([h], "FAC01", vi)))
            except Exception:
                pass
        # trung (ma, ly) lap lai -> mot dong
        r2 = nn._cau_hoi([h, dict(h), dict(h)], "FAC01", vi)
        check("trung gop " + tag, r2 == r, r2)

for hl in (5, "abc", {"a": 1}, None, 3.2, True, b"x", set(), [None, 5, "a", [], {"ma": "Q"}], (1,), object()):
    for vi in (True, False):
        for loc in ("vi", "en", "ko", None, 5):
            try:
                check("hoi_lai lạ %r" % (str(hl)[:20],), isinstance(nn._cau_hoi(hl, "FAC01", vi), str))
            except Exception as e:
                check("hoi_lai lạ %r" % (str(hl)[:20],), False, repr(e))
    for loc in ("vi", "en", "ko", None, 5, "KO-kr"):
        try:
            check("khong_dong lạ %r/%r" % (str(hl)[:15], loc), isinstance(nl.ghi_chu_khong_dong(hl, loc), str))
        except Exception as e:
            check("khong_dong lạ %r/%r" % (str(hl)[:15], loc), False, repr(e))

# hoi_lai hop le: ma_go truthy khong phai chuoi / list ly_do trong nhieu dong
mix = [{"ma_go": 5, "ly_do": ["a"]}, {"ma": "L9", "ly_do": {"k": 1}}, {"ma_go": "", "ma": "LZ", "ly_do": {1}}, {"ma_go": [], "ly_do": b"b"}]
for vi in (True, False):
    r = nn._cau_hoi(mix, "DJVN1", vi)
    check("mix 4 dong", len(r.split("\n")) == 4, r)
    check("ma_go rong -> LZ", "LZ" in r, r)

# khong_dong: khu trung, ky tu vo hinh, rong, so; 3 locale
for loc, tail in (("vi", "line khác"), ("en", "more"), ("ko", "외")):
    for n in (0, 1, 8, 9, 40):
        ds = ["M%d" % i for i in range(n)]
        r = nl.ghi_chu_khong_dong(ds + ds[:3] + [None, 5, "", "  ", "​"], loc)
        check("kd %s n=%d" % (loc, n), (r == "") if n == 0 else ((tail in r) == (n > 8)), r)
        if n > 8:
            check("kd M %s %d" % (loc, n), "%d" % (n - 8) in r, r)
for loc in ("vi", "en", "ko"):
    ds = ["A", "B", "C"]
    check("kd y he cu %s" % loc, nl.ghi_chu_khong_dong(ds, loc) == cu_gc(ds, loc))

# ids: str / None / long / lồng
for ids in ("abc", None, 5, [], [[1, 2], [3]], list(range(30)), [1, 1, 1], ["", None, " "]):
    for vi in (True, False):
        try:
            r = nn._cau_hoi([{"ma": "L", "ly_do": "nhieu_pk", "ids": ids}], "FAC01", vi)
            check("ids %r" % (str(ids)[:20],), isinstance(r, str))
        except Exception as e:
            check("ids %r" % (str(ids)[:20],), False, repr(e))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
