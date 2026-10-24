# -*- coding: utf-8 -*-
"""MUSE-C23 tester (S3) — synthesis._column_notes: tong SL lo / tong NG / ty le NG chung tren CUNG tap dong du.
So voi ham cu (synthesis.py tai c0f2813, chep vao tempfile.mkdtemp) khi moi dong du; rac / NaN / inf / am / bool / chuoi;
khong bao gio "nan"/"inf"; hieu nang 100k dong; 4 dot bien (a-d) tren ban chep mkdtemp. 0 Groq / MES / DB.
Chay: python tests/test_c23_tester.py (tu Backend)."""
import importlib.util
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
from app.ai import synthesis as S  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:240])


# BAI56 v5 (tester sua, chi doi ten khoa): bang gio phat khoa ky thuat; ham cu (c0f2813) doc khoa Viet -> dich nguoc
# khoa moi -> khoa cu truoc khi dua cho ham cu
_KHOA_CU = {"report_file": "Biên bản", "ng_percent": "Tỷ lệ NG %", "lot_qty": "SL lô", "ng_qty": "NG", "receipt_no": "Phiếu nhập", "result": "Kết quả"}


def khoa_cu(rows):
    return [{_KHOA_CU.get(k, k): v for k, v in r.items()} if isinstance(r, dict) else r for r in rows]


def dem(mod, rows, vi=True):
    for n in mod._column_notes(rows, vi):
        if n.startswith("SỐ ĐẾM CHÍNH XÁC") or n.startswith("EXACT COUNTS"):
            return n
    return None


def R(lot, ng, **kw):
    r = {"report_file": "bb.pdf", "ng_percent": 1.0, "lot_qty": lot, "ng_qty": ng}
    r.update(kw)
    return r


tmp = tempfile.mkdtemp(prefix="sun_c23t_")
try:
    # ---- ham cu (c0f2813) de so chuoi
    src_cu = subprocess.run(["git", "show", "c0f2813:Backend/app/ai/synthesis.py"], cwd=BACKEND, capture_output=True,
                            text=True, encoding="utf-8").stdout
    check("lay duoc synthesis.py cu", "def _column_notes" in src_cu)
    p_cu = os.path.join(tmp, "synthesis_cu.py")
    open(p_cu, "w", encoding="utf-8").write(src_cu)
    sp = importlib.util.spec_from_file_location("synthesis_cu", p_cu)
    # BAI56 v5 (tester sua): ham cu import response_blocks._LABELS_VI/_EN (da bo, nguon nhan nay la columns.NHAN). Cap lai
    # DUNG hai bang do tu columns.NHAN de ham cu van doi nhan nhu luc do (khong thi no im lang bo qua doi nhan)
    import app.response_blocks as _rb  # noqa: E402
    from app import columns as _columns  # noqa: E402
    _rb._LABELS_VI = {k: v["vi"] for k, v in _columns.NHAN.items()}
    _rb._LABELS_EN = {k: v["en"] for k, v in _columns.NHAN.items()}
    CU = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(CU)

    # ---- 1. vi du cua de
    vd = [R(1000, 10), R(None, 40), R(float("nan"), 5)]
    v, e = dem(S, vd, True), dem(S, vd, False)
    check("1 vi: 10/1000 = 1.000%", "tổng SL lô 1,000, tổng NG 10, tỷ lệ NG chung 1.000%" in (v or ""), v)
    check("1 vi: bo 2 dong", "(bỏ 2 dòng thiếu/không đọc được SL lô hoặc NG)" in (v or ""), v)
    check("1 en: 10/1000 = 1.000%", "total lot qty 1,000, total NG 10, overall NG rate 1.000%" in (e or ""), e)
    check("1 en: 2 rows skipped", "(2 rows skipped: lot qty or NG missing/unreadable)" in (e or ""), e)

    # ---- 2. moi dong du -> chuoi Y HET ham cu (>= 300 bo, seed co dinh)
    rnd = random.Random(2310)
    khac = 0
    for i in range(400):
        rows = []
        for _ in range(rnd.randint(1, 30)):
            kieu = rnd.random()
            lot = rnd.choice([rnd.randint(0, 100000), rnd.uniform(0, 5e4), str(rnd.randint(0, 99999)),
                              "{:,}".format(rnd.randint(1000, 999999)), 0])
            ng = rnd.choice([rnd.randint(0, 500), rnd.uniform(0, 300), str(rnd.randint(0, 99)), 0])
            if kieu < 0.1:
                rows.append(R(lot, ng, **{"receipt_no": "P%d" % rnd.randint(1, 4), "result": rnd.choice(["PASS", "NG"])}))
            else:
                rows.append(R(lot, ng))
        for vi in (True, False):
            a, b = S._column_notes(rows, vi), CU._column_notes(khoa_cu(rows), vi)
            if not vi:  # BAI56 v5 (sua loi that): chu giai en nay ke ten cot bang nhan en (ham cu in chu Viet 'Biên bản' /
                # theo 'Kết quả'...). Pham vi C23 la ghi chu SO DEM -> ban en so ghi chu so dem sau khi dich nhan ve chu cu;
                # ban vi so TOAN BO chu giai y het ham cu
                def _dem_en(L):
                    return [x for x in L if x.startswith("EXACT COUNTS")]
                for _en, _vi in (("Report", "Biên bản"), ("Result", "Kết quả"), ("Receipt no.", "Phiếu nhập"),
                                 ("Status", "Tình trạng")):
                    a = [x.replace("by '%s'" % _en, "theo '%s'" % _vi).replace("'%s'" % _en, "'%s'" % _vi) for x in a]
                a, b = _dem_en(a), _dem_en(b)
            khac += a != b
            check("2 bo %d vi=%s moi dong du: Y HET ham cu" % (i, vi), a == b,
                  ([x for x in a if x not in b][:1], [x for x in b if x not in a][:1]))
    print("GHI CHU  2: %d / 800 khac ham cu" % khac)

    # ---- 3. bien
    def co(rows, vi, s):
        n = dem(S, rows, vi) or ""
        check("3 %r vi=%s chua %r" % (rows if len(repr(rows)) < 120 else "...", vi, s), s in n, n)

    def khong(rows, vi, s):
        n = dem(S, rows, vi) or ""
        check("3 %r vi=%s KHONG chua %r" % (rows if len(repr(rows)) < 120 else "...", vi, s), s not in n, n)

    rac = [R(None, None), R("abc", 5), R("", 3), R(True, 1), R(5, False), R([1], 2), R({"a": 1}, 1), R(float("inf"), 1),
           R(1, float("-inf")), R(-10, 1), R(10, -1), R(float("nan"), float("nan"))]
    for r in rac:
        co([r], True, "chưa tính được (không dòng nào đủ SL lô và NG)")
        co([r], True, "(bỏ 1 dòng thiếu/không đọc được SL lô hoặc NG)")
        co([r], False, "not computable (no row has both lot qty and NG)")
        co([r], False, "(1 rows skipped: lot qty or NG missing/unreadable)")
        khong([r], True, "tổng SL lô = 0")
    co(rac + [R(200, 4)], True, "tổng SL lô 200, tổng NG 4, tỷ lệ NG chung 2.000%% (bỏ %d dòng" % len(rac))
    # tong SL lo = 0 tren dong du
    co([R(0, 0), R(0, 0)], True, "chưa tính được (tổng SL lô = 0)")
    khong([R(0, 0)], True, "bỏ")
    co([R(0, 3), R(None, 1)], True, "chưa tính được (tổng SL lô = 0) (bỏ 1 dòng")
    co([R(0, 0)], False, "not computable (total lot qty = 0)")
    # chuoi VN / EN
    co([R("1.234,5", "12,5")], True, "tổng SL lô 1,234, tổng NG 12")
    co([R("1,200", "12")], True, "tổng SL lô 1,200, tổng NG 12, tỷ lệ NG chung 1.000%")
    co([R("50%", 1)], True, "tổng NG 1")
    # dong khong phai dict: bo qua, khong tinh vao so dong bo
    rows = [R(100, 1), "x", None, 5, ["a"], R(100, 1)]
    rows2 = [r for r in rows if isinstance(r, dict)] + [{"report_file": "b"}]
    co(rows, True, "tổng SL lô 200, tổng NG 2, tỷ lệ NG chung 1.000%.")
    khong(rows, True, "bỏ")
    # dong dict thieu ca hai cot -> la dong bo (thieu SL lo / NG)
    co(rows2, True, "(bỏ 1 dòng thiếu/không đọc được SL lô hoặc NG)")
    # khong co dong bo -> khong them gi (d)
    for rr in ([R(1000, 10)], [R(1, 0)], [R(0, 0)]):
        khong(rr, True, "bỏ ")
        khong(rr, False, "skipped")
    # k dem dung
    for k in range(0, 7):
        rr = [R(100, 1)] + [R(None, 1)] * k
        n = dem(S, rr, True) or ""
        check("3 k=%d dem dung" % k, (("(bỏ %d dòng" % k) in n) if k else ("bỏ" not in n), n)
    # rows rong / khong phai list
    for rr in ([], None, "abc", 5, {"a": 1}):
        try:
            out = S._column_notes(rr, True)
            check("3 rows=%r khong vo, tra list" % (rr,), isinstance(out, list), out)
        except Exception as ex:  # noqa: BLE001
            check("3 rows=%r khong vo" % (rr,), False, ex)

    # ---- 4. khong bao gio nan / inf (>= 1000 bo rac)
    rnd = random.Random(23)
    RAC = [None, "", "abc", True, False, float("nan"), float("inf"), float("-inf"), -5, -0.0, 0, "1.234,5", "1,200",
           "nan", "inf", "-inf", "1e309", [1], {"x": 1}, 1e308, "  12  ", "١٢", "１２", 3, 7.5, 1000]
    xau = 0
    for i in range(1200):
        rows = [R(rnd.choice(RAC), rnd.choice(RAC)) for _ in range(rnd.randint(1, 12))]
        for vi in (True, False):
            n = dem(S, rows, vi) or ""
            bad = bool(re.search(r"(?<![a-z])(?:nan|inf)(?![a-z])", n, re.I))
            xau += bad
            if i < 150:
                check("4 bo rac %d vi=%s khong nan/inf" % (i, vi), not bad, n)
            elif bad and xau <= 3:
                print("  co nan/inf:", n[:200])
    check("4 1200 bo rac x vi/en: khong 'nan'/'inf' (%d xau)" % xau, xau == 0, xau)

    # ---- 4b. tong tran so (moi dong huu han, tong = inf): KHONG duoc in so bia (tong 0 / 0.000%)
    for rr, ten in (([R(1e308, 1), R(1e308, 1)], "tong SL lo tran"), ([R(1000, 1e308), R(1000, 1e308)], "tong NG tran"),
                    ([R(1e308, 1e308), R(1e308, 1e308)], "ca hai tran")):
        for vi in (True, False):
            n = dem(S, rr, vi) or ""
            bia = bool(re.search(r"(?:tổng SL lô|tổng NG|total lot qty|total NG) 0[,.]|(?:tổng SL lô|tổng NG|total lot qty|total NG) 0(?![\d,.])"
                                 r"|0\.000%|tổng SL lô = 0|total lot qty = 0", n))
            check("4b %s vi=%s: khong in so bia (tong 0 / 0.000%% / 'tổng SL lô = 0')" % (ten, vi), not bia, n)

    # ---- 5. hieu nang 100k dong
    rows = [R(1000, 3) if i % 3 else R(None, 1) for i in range(100000)]
    t0 = time.perf_counter()
    n = dem(S, rows, True)
    d = time.perf_counter() - t0
    check("5 100k dong < 1 s (%.2f s)" % d, d < 1.0, d)
    check("5 100k dong so dung", "(bỏ 33334 dòng" in (n or "") and "tỷ lệ NG chung 0.300%" in (n or ""), n)

    # ---- 6. dot bien a-d tren ban chep mkdtemp cua synthesis.py MOI
    src = open(os.path.join(BACKEND, "app", "ai", "synthesis.py"), encoding="utf-8").read()

    def nap(s, ten):
        p = os.path.join(tmp, ten + ".py")
        open(p, "w", encoding="utf-8").write(s)
        spx = importlib.util.spec_from_file_location(ten, p)
        m = importlib.util.module_from_spec(spx)
        spx.loader.exec_module(m)
        return m

    def ca_dot_bien(M):
        """So ca SAI cua M tren bo kiem rut gon (vi du de, rac, khong-bo, nan/inf)."""
        sai = 0
        n = dem(M, [R(1000, 10), R(None, 40), R(float("nan"), 5)], True) or ""
        sai += "tỷ lệ NG chung 1.000%" not in n or "(bỏ 2 dòng" not in n
        n = dem(M, [R(1000, 10)], True) or ""
        sai += "bỏ" in n
        for r in rac:
            n = dem(M, [r] + [R(100, 1)], True) or ""
            sai += bool(re.search(r"nan|inf", n)) or "tổng SL lô 100, tổng NG 1" not in n
        return sai

    DOT = {
        "a: tra lai 'or 0' cho NG": ("_v_ng = _num(_r.get(\"ng_qty\"))",
                                     "_v_ng = _num(_r.get(\"ng_qty\")) or 0"),
        "b: bo kiem isfinite": ("if (_v_lot is None or _v_ng is None or not math.isfinite(_v_lot)\n"
                                "                        or not math.isfinite(_v_ng) or _v_lot < 0 or _v_ng < 0):",
                                "if (_v_lot is None or _v_ng is None or _v_lot < 0 or _v_ng < 0):"),
        "c: bo ghi chu dong bo": ("if _n_skip > 0 else \"\"\n            _skip_en",
                                  "if False else \"\"\n            _skip_en"),
        "d: them ghi chu khi k = 0": ("_skip_vi = f\" (bỏ {_n_skip} dòng thiếu/không đọc được SL lô hoặc NG)\" if _n_skip > 0",
                                      "_skip_vi = f\" (bỏ {_n_skip} dòng thiếu/không đọc được SL lô hoặc NG)\" if _n_skip >= 0"),
    }
    for i, (ten, (a, b)) in enumerate(DOT.items()):
        check("6 dot bien %s: tim duoc doan ma" % ten, src.count(a) == 1, src.count(a))
        if src.count(a) == 1:
            M = nap(src.replace(a, b), "syn_dot_%d" % i)
            check("6 dot bien %s phai lam test do" % ten, ca_dot_bien(M) > 0)
    check("6 ban goc qua bo kiem rut gon", ca_dot_bien(S) == 0, ca_dot_bien(S))
    # GHI NHAN (khong tinh loi, ngoai khoi duoc sua — _num / chi_so.so_bang co tu truoc C23)
    try:
        dem(S, [R(10 ** 400, 1)], True)
    except OverflowError:
        print("GHI NHAN _num(10**400) nem OverflowError -> _column_notes vo (ham cu cung vay; _num ngoai pham vi C23)")
    n = dem(S, [R("1.200", "6")], True) or ""
    if "tổng SL lô 1,200" not in n:
        print("GHI NHAN 'SL lô' chuoi \"1.200\" doc la 1.2 (so_bang kieu EN; ham cu cung vay):", n[-60:])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
