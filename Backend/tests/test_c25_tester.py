# -*- coding: utf-8 -*-
"""MUSE-C25 tester: cat danh sach dai o nhieu_line_noi._cau_hoi + nhieu_line.ghi_chu_khong_dong (thuan, 0 Groq/MES).
Ban cu nap tu `git show f742c46:<duong>` vao mktemp; dot bien chay tren ban sao mktemp (khong dung ma that)."""
import ast
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time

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
    """Cat ham `ten` tu nguon, exec trong bang ten cua module `mod`."""
    cay = ast.parse(src)
    for n in cay.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == ten:
            ns = dict(vars(mod))
            exec(compile(ast.Module([n], []), "<c25>", "exec"), ns)
            return ns[ten]
    raise KeyError(ten)


TMP = tempfile.mkdtemp()
try:
    def git_show(p):
        r = subprocess.run(["git", "-C", BACKEND, "show", "f742c46:Backend/" + p], capture_output=True)
        out = os.path.join(TMP, p.replace("/", "_"))
        with open(out, "wb") as f:
            f.write(r.stdout)
        return r.stdout.decode("utf-8")

    SRC_NOI_CU = git_show("app/planner/nhieu_line_noi.py")
    SRC_NL_CU = git_show("app/planner/nhieu_line.py")
    cu_cau = lay_ham(SRC_NOI_CU, "_cau_hoi", nn)
    cu_ghi = lay_ham(SRC_NL_CU, "ghi_chu_khong_dong", nl)
    check("nap duoc 2 ham cu", callable(cu_cau) and callable(cu_ghi))

    SRC_NOI = open(os.path.join(BACKEND, "app/planner/nhieu_line_noi.py"), encoding="utf-8").read()
    SRC_NL = open(os.path.join(BACKEND, "app/planner/nhieu_line.py"), encoding="utf-8").read()

    def mk(m):
        return {"ma_go": "L%d" % m, "ly_do": "khong_thay"}

    def so_dong(s):
        return len(s.split("\n")) if s else 0

    def bo_cau(cau, ghi):
        """Bo 12 ca cau cho dot bien: tra ve list (ten, dieu kien)."""
        out = []
        for n in (0, 1, 8, 9, 30, 500):
            for vi in (True, False):
                s = cau([mk(i) for i in range(n)], "FAC01", vi)
                out.append(("cau n=%d vi=%s dong" % (n, vi), so_dong(s) == min(n, 8) + (1 if n > 8 else 0), so_dong(s)))
                if n > 8:
                    cuoi = s.split("\n")[-1]
                    out.append(("cau n=%d vi=%s M" % (n, vi), re.search(r"\b%d\b" % (n - 8), cuoi) is not None, cuoi))
        # 12 muc 5 trung
        hl = [mk(i) for i in range(7)] + [mk(0), mk(1), mk(2), mk(3), mk(4)]
        s = cau(hl, "FAC01", True)
        out.append(("12 muc 5 trung -> 7 dong, khong 'khac'", so_dong(s) == 7 and "khác" not in s, s))
        # trung theo ma cat 40 ky tu
        hl = [{"ma_go": "A" * 40 + "x", "ly_do": "khong_thay"}, {"ma_go": "A" * 40 + "y", "ly_do": "khong_thay"}]
        out.append(("trung sau cat 40", so_dong(cau(hl, "F", True)) == 1, cau(hl, "F", True)))
        # cung ma khac ly_do khong gop
        hl = [{"ma_go": "A", "ly_do": "khong_thay"}, {"ma_go": "A", "ly_do": "ghep_gach"}]
        out.append(("cung ma khac ly_do giu ca hai", so_dong(cau(hl, "F", True)) == 2, ""))
        # nhieu_pk
        for n, mong in ((3, 3), (8, 8), (9, 8), (50, 8)):
            ids = [str(i) for i in range(n)]
            ids2 = ids + ids[:2]  # co trung
            for vi in (True, False):
                s = cau([{"ma_go": "L1", "ly_do": "nhieu_pk", "ids": ids2}], "FAC01", vi)
                ph = s[s.index("(id ") + 4: s.rindex(")")] if "(id " in s else ""
                parts = [p.strip() for p in ph.split(",")]
                that = [p for p in parts if re.fullmatch(r"\d+", p)]
                out.append(("pk n=%d vi=%s so id" % (n, vi), len(that) == mong, ph))
                if n > 8:
                    out.append(("pk n=%d vi=%s M" % (n, vi), parts[-1] == (("và %d id khác" if vi else "and %d more") % (n - 8)), parts[-1]))
                else:
                    out.append(("pk n=%d vi=%s khong 'khac'" % (n, vi), "khác" not in ph and "more" not in ph, ph))
        s = cau([{"ma_go": "L1", "ly_do": "nhieu_pk", "ids": [None, "", "5", 5, "5"]}], "F", True)
        out.append(("pk bo None/rong, khu trung 5/'5'", "(id 5)" in s, s))
        # ghi chu
        for n in (0, 1, 8, 9, 40):
            ma = ["M%d" % i for i in range(n)]
            ma2 = ma + ma[:3]
            for loc, tail in (("vi", "và %d line khác"), ("en", "and %d more"), ("ko", "외 %d개"), (None, "và %d line khác")):
                s = ghi(ma2, loc)
                if n == 0:
                    out.append(("ghi n=0 %s" % loc, s == "", s))
                    continue
                if n > 8:
                    out.append(("ghi n=%d %s", tail % (n - 8) in s and "M7," in s and "M8" not in s, s))
                else:
                    out.append(("ghi n=%d %s khong cat" % (n, loc), ("M%d" % (n - 1)) in s and "khác" not in s and "more" not in s and "외" not in s, s))
                out.append(("ghi n=%d %s khu trung" % (n, loc), s.count("M0") == 1, s))
        out.append(("ghi mau lan", "M0" in ghi(["M0", None, 5, "", "  ", "​M0​", "M0"], "vi") and ghi(["M0", None, 5, "", "​"], "vi").count("M0") == 1, ghi(["M0", None, 5, "", "​"], "vi")))
        return out

    # ---- ban that
    for ten, ok, info in bo_cau(nn._cau_hoi, nl.ghi_chu_khong_dong):
        check(ten, ok, info)

    # ---- doi chung ban cu: ca khong doi (<=8 muc, khong trung) >= 300 bo ngau nhien
    rng = random.Random(20261021)
    LYDO = ["khong_thay", "ghep_gach", "nhieu_pk", None, "khac"]
    soca = 0
    for k in range(400):
        n = rng.randint(0, 8)
        hl = []
        for i in range(n):
            h = {"ma_go": "L%d_%s" % (i, rng.choice(["a", "B", "ê", "x" * 45])), "ly_do": rng.choice(LYDO)}
            if h["ly_do"] == "nhieu_pk":
                h["ids"] = [str(rng.randint(1, 99)) + "_" + str(j) for j in range(rng.randint(0, 8))]
            if rng.random() < 0.15:
                h["ma"] = h.pop("ma_go")
            hl.append(h)
        vi = rng.random() < 0.5
        a, b = cu_cau(hl, "DJVN1", vi), nn._cau_hoi(hl, "DJVN1", vi)
        check("doi chung cau #%d" % k, a == b, (a, b))
        ma = ["%s%d" % (rng.choice("AB-ê "), i) for i in range(rng.randint(0, 8))]
        for loc in ("vi", "en", "ko", None, "EN"):
            a, b = cu_ghi(ma, loc), nl.ghi_chu_khong_dong(ma, loc)
            check("doi chung ghi #%d %s" % (k, loc), a == b, (a, b))
        soca += 1
    check(">= 300 bo ngau nhien", soca >= 300)

    # ---- ma_go falsy -> roi ve 'ma' nhu ban cu (ma_go="" / 0 va ma="X")
    for mg in ("", 0, None):
        hl = [{"ma_go": mg, "ma": "XX", "ly_do": "khong_thay"}]
        check("ma_go=%r + ma='XX' giong ban cu" % (mg,), cu_cau(hl, "F", True) == nn._cau_hoi(hl, "F", True),
              (cu_cau(hl, "F", True), nn._cau_hoi(hl, "F", True)))

    # ---- dau vao la: khong nem loi
    LA = [None, [], [None], [1, "a", [], (), {}], [{"ma_go": None}], [{"ma_go": 5, "ly_do": "x"}],
          [{"ma_go": "x" * 10000, "ly_do": "khong_thay"}], [{"ma_go": "a​‮", "ly_do": "khong_thay"}],
          [{"ma_go": "a", "ly_do": "nhieu_pk", "ids": None}], [{"ma_go": "a", "ly_do": "nhieu_pk", "ids": "123456789"}],
          [{"ma_go": "a", "ly_do": "nhieu_pk", "ids": [[1, 2], [3, [4]], None, {"a": 1}, 7.5]}],
          [{"ma_go": "a", "ly_do": "nhieu_pk", "ids": 5}], [{"ma_go": "a", "ly_do": "nhieu_pk", "ids": {"a": 1}}],
          [{"ma_go": "a", "ly_do": ["lis"]}], [{"ma_go": "a", "ly_do": {"x": 1}}], [{"ma_go": ["l"], "ly_do": "khong_thay"}],
          "chuoi", (mk(1), mk(2)), [{"ma_go": "a", "ly_do": "nhieu_pk", "ids": [["x"] * 3] * 20}]]
    for i, x in enumerate(LA):
        for vi in (True, False):
            try:
                r = nn._cau_hoi(x, "F", vi)
                check("cau la #%d tra str" % i, isinstance(r, str), r)
            except Exception as e:
                check("cau la #%d khong nem (%s)" % (i, type(e).__name__), False, repr(e))
    LG = [None, [], "", "abc", 5, {}, {"a"}, [None], [5, 1.5, None, "", " ", "​", "\x00", "a", "a"], ["x" * 10000] * 3,
          ["​‌"], [["a"]], (str(i) for i in range(3)), ["a"] * 50, ["é", "é"], [{"a": 1}]]
    for i, x in enumerate(LG):
        for loc in ("vi", "en", "ko", None, 5, "", "ko-KR", b"ko"):
            try:
                r = nl.ghi_chu_khong_dong(x, loc)
                check("ghi la #%d/%r tra str" % (i, loc), isinstance(r, str), r)
            except Exception as e:
                check("ghi la #%d/%r khong nem (%s)" % (i, loc, type(e).__name__), False, repr(e))
    for kd in ({"a", "b"}, ("a", "b")):
        check("khong_dong %s giong ban cu" % type(kd).__name__, cu_ghi(kd, "vi") == nl.ghi_chu_khong_dong(kd, "vi"))
    check("chuoi rat dai bi cat 40", len(nl.ghi_chu_khong_dong(["x" * 10000], "en")) < 200)
    check("ky tu vo hinh khong lot", "​" not in nl.ghi_chu_khong_dong(["a​b"], "vi"))
    check("khong_dong chi chuoi 'abc' -> rong", nl.ghi_chu_khong_dong("abc", "vi") == "")
    check("cau 10000 ky tu cat 40", max(len(l) for l in nn._cau_hoi([{"ma_go": "x" * 10000, "ly_do": "khong_thay"}], "F", True).split("\n")) < 300)

    # ---- hieu nang 100k
    big = [{"ma_go": "L%d" % i, "ly_do": "khong_thay"} for i in range(100000)]
    t0 = time.perf_counter()
    r = nn._cau_hoi(big, "F", True)
    dt = time.perf_counter() - t0
    check("100k muc hoi lai < 1 s (%.2fs)" % dt, dt < 1.0, dt)
    check("100k: 9 dong, M=99992", so_dong(r) == 9 and "99992" in r.split("\n")[-1], r[-80:])
    t0 = time.perf_counter()
    nl.ghi_chu_khong_dong(["M%d" % i for i in range(100000)], "vi")
    dt = time.perf_counter() - t0
    check("100k ma khong dong < 1 s (%.2fs)" % dt, dt < 1.0, dt)

    # ---- 4 dot bien (ban sao mktemp): bo test phai do
    def dot_bien(ten, sua_noi, sua_nl):
        a, b = SRC_NOI, SRC_NL
        for tu, den in sua_noi:
            if tu not in a:
                return check("dot bien %s: mau co trong nguon" % ten, False, tu)
            a = a.replace(tu, den, 1)
        for tu, den in sua_nl:
            if tu not in b:
                return check("dot bien %s: mau co trong nguon" % ten, False, tu)
            b = b.replace(tu, den, 1)
        for nm_, s in (("noi", a), ("nl", b)):
            with open(os.path.join(TMP, "dotbien_%s_%s.py" % (ten, nm_)), "w", encoding="utf-8") as f:
                f.write(s)
        cau = lay_ham(a, "_cau_hoi", nn)
        ghi = lay_ham(b, "ghi_chu_khong_dong", nl)
        do = [t for t, ok, _ in bo_cau(cau, ghi) if not ok]
        check("dot bien %s lam test do (%d ca do)" % (ten, len(do)), len(do) > 0)

    dot_bien("a_bo_khu_trung", [("        if key in seen:\n            continue\n", "")],
             [("if t and t not in seen:", "if t:")])
    dot_bien("b_cat_9", [("if len(ids) > 8:", "if len(ids) > 9:"), ("ids[:8]", "ids[:9]"), ("len(ids) - 8", "len(ids) - 9")],
             [("if len(mas) > 8:", "if len(mas) > 9:"), ("mas[:8]", "mas[:9]"), ("len(mas) - 8", "len(mas) - 9")])
    dot_bien("c_M_hang_so", [("m = len(ids) - 8", "m = 5")], [("mcount = len(mas) - 8", "mcount = 5")])
    dot_bien("d_khac_khi_n_bang_8", [("if len(ids) > 8:", "if len(ids) >= 8:"), ("len(ids) - 8", "max(1, len(ids) - 8)")],
             [("if len(mas) > 8:", "if len(mas) >= 8:"), ("len(mas) - 8", "max(1, len(mas) - 8)")])
    # dot bien (b/d) cua _cau_hoi qua rut_gon_dong: doi hang so HOI_LAI_TOI_DA
    from app.planner import ten_goi_map as tgm
    goc = tgm.rut_gon_dong

    def b9(d, loc="vi", toi_da=9):
        return goc(d, loc, 9)

    def hang_so(d, loc="vi", toi_da=8):
        return goc(d, loc, toi_da).replace("%d" % 0, "0")
    tgm.rut_gon_dong = b9
    try:
        do = [t for t, ok, _ in bo_cau(nn._cau_hoi, nl.ghi_chu_khong_dong) if not ok and t.startswith("cau")]
        check("dot bien cat 9 qua rut_gon_dong (cau_hoi) lam test do", len(do) > 0)
    finally:
        tgm.rut_gon_dong = goc
    tgm.rut_gon_dong = lambda d, loc="vi", toi_da=8: "\n".join(map(str, d[:8])) + ("\nvà 5 mục khác" if len(d) > 8 else "")
    try:
        do = [t for t, ok, _ in bo_cau(nn._cau_hoi, nl.ghi_chu_khong_dong) if not ok and t.startswith("cau")]
        check("dot bien M hang so qua rut_gon_dong lam test do", len(do) > 0)
    finally:
        tgm.rut_gon_dong = goc
    tgm.rut_gon_dong = lambda d, loc="vi", toi_da=8: "\n".join(map(str, d[:8])) + ("\nvà %d mục khác" % (len(d) - 8) if len(d) >= 8 else "")
    try:
        do = [t for t, ok, _ in bo_cau(nn._cau_hoi, nl.ghi_chu_khong_dong) if not ok and t.startswith("cau")]
        check("dot bien 'khac' khi n=8 qua rut_gon_dong lam test do", len(do) > 0)
    finally:
        tgm.rut_gon_dong = goc
    # khu trung _cau_hoi (a) bang cach thay hoi_lai
    check("ban that sau dot bien van sach", all(ok for _, ok, _ in bo_cau(nn._cau_hoi, nl.ghi_chu_khong_dong)))
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
