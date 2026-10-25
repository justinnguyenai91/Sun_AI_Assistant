# -*- coding: utf-8 -*-
"""B53e1 + B53e5 — kiem thu doc lap (tester). Khong goi Groq / MES / Redis / DB.

A. nhan_dien_chi_so: cau "nhat" khong phai xep hang, phu dinh, en, khong dau, hai chieu, tu la -> None.
B. tra_loi_chi_so: moi so trong cau tra loi phai co trong rows; rows bien (None, NaN, am, chuoi, khong lo, 0 dong,
   hoa, hai nha may).
C. expected.py: sua khong doi dap an cac ca cu (so voi ban 027d3d9 tren snapshot that, neu co).
D. run_eval B53e5: chi bo dong BAT DAU bang "ℹ️".
"""
import importlib.util
import io
import math
import os
import re
import subprocess
import sys
import tempfile
import shutil

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests", "eval"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.ai import chi_ra_top as C  # noqa: E402

OK = BAD = 0


def check(ten, cond, chi_tiet=""):
    global OK, BAD
    if cond:
        OK += 1
    else:
        BAD += 1
        print("  SAI:", ten, chi_tiet)


def nd(q, e):
    return C.nhan_dien_chi_so(q, e)


# ---------------------------------------------------------------- A
for q, e in [
    ("máy nào dừng mới nhất?", "loss_time"), ("máy nào dừng ít nhất 3 ngày?", "loss_time"),
    ("máy nào dừng nhất định?", "loss_time"), ("line nào thống nhất OEE?", "oee"),
    ("máy nào không dừng nhiều nhất?", "loss_time"), ("which machine did not stop the most?", "loss_time"),
    ("which machine never stopped the most", "loss_time"),
    ("line nào OEE thấp nhất và cao nhất", "oee"), ("line nào lỗi ít nhất", "defect"),
    ("máy nào dừng ít nhất", "loss_time"), ("nhà máy nào dừng nhiều nhất", "loss_time"),
    ("máy nào dừng nhiều nhất line PR01", "loss_time"), ("line nào lỗi nhiều nhất do trầy xước", "defect"),
    ("line nào OEE thấp nhất top 3", "oee"), ("", "oee"), (None, "oee"), ("   ", "defect"),
    ("máy nào dừng nhiều nhất?", "production"), ("máy nào dừng nhiều nhất?", None), ("line nào lỗi nhiều nhất?", "loss_time"),
    ("máy nào lỗi nhiều nhất?", "defect"), ("máy nào OEE thấp nhất?", "oee"),
    ("라인 중 OEE 가장 낮은 line nào thấp nhất", "oee"), ("가장 많이 멈춘 máy nào dừng nhiều nhất", "loss_time"),
    ("line nào OEE thấp nhất " + "x" * 400, "oee"), ("máy nào dừng nhiều nhất tại sao", "loss_time"),
    ("máy nào dừng nhiều lần nhất và lâu nhất", "loss_time"),
]:
    check("A None: %r/%s" % (q, e), nd(q, e) is None, str(nd(q, e)))

for q, e, kind, order in [
    ("máy nào dừng nhiều nhất?", "loss_time", "equipment", "desc"),
    ("MAY NAO DUNG LAU NHAT", "loss_time", "equipment", "desc"),
    ("which machine stopped the most?", "loss_time", "equipment", "desc"),
    ("Which line has the lowest OEE?", "oee", "line", "asc"),
    ("which line has the highest oee", "oee", "line", "desc"),
    ("line nào OEE thấp nhất", "oee", "line", "asc"),
    ("line nao bi loi nhieu nhat thang 8", "defect", "line", "desc"),
    ("line nào lỗi nhiều nhất 2026-08", "defect", "line", "desc"),
]:
    r = nd(q, e)
    check("A bat: %r" % q, bool(r) and r["kind"] == kind and r["order"] == order, str(r))

# ---------------------------------------------------------------- B
def so_trong_cau(txt):
    return re.findall(r"\d[\d.,]*\d|\d", txt)


def tra(spec, rows, loc="vi"):
    return C.tra_loi_chi_so(spec, rows, loc)


S_MAY = {"kind": "equipment", "order": "desc", "metric": "loss_minutes", "entity": "loss_time"}
S_LAN = dict(S_MAY, metric="loss_count")
S_LINE_OEE = {"kind": "line", "order": "asc", "metric": "oee_pct", "entity": "oee"}
S_LOI = {"kind": "line", "order": "desc", "metric": "defect_count", "entity": "defect"}

rows = [{"equipment": "M1", "loss_minutes": 10.0}, {"equipment": "M2", "loss_minutes": 123.4},
        {"equipment": "M3", "loss_minutes": 55.5}]
t = tra(S_MAY, rows)
check("B top M2", t and "M2" in t and "123" in t and "M1" not in t and "M3" not in t, str(t))
for tt in (tra(S_MAY, rows), tra(S_MAY, rows, "en")):
    nums = {float(x.replace(",", ".")) for x in so_trong_cau(tt)}
    check("B so co trong rows", all(n in (123.4, 123.0, 4.0, 2.0) or abs(n - 123.4) < 0.06 for n in nums), tt)

check("B 0 dong -> 'Khong co du lieu'", "Không có dữ liệu" in (tra(S_MAY, []) or ""), str(tra(S_MAY, [])))
check("B rows None -> None", tra(S_MAY, None) is None)
check("B rows chuoi -> None", tra(S_MAY, "abc") is None)
check("B spec None -> None", tra(None, rows) is None)
# BAI56 vong 2 (moi cau o khung_tra_loi, day du vi/en/ko; C24L la -> en): ko co cau ko, khong con None
_k = tra(S_MAY, rows, "ko") or ""
check("B locale ko -> cau tieng Han", any("\uac00" <= c <= "\ud7a3" for c in _k) and "M" in _k)
check("B 1 dong", "M9" in (tra(S_MAY, [{"equipment": "M9", "loss_minutes": 1}]) or ""))
check("B hoa", all(k in (tra(S_MAY, [{"equipment": "A", "loss_minutes": 5}, {"equipment": "B", "loss_minutes": 5}]) or "")
                   for k in ("A", "B")))
bad = [{"equipment": "M1", "loss_minutes": float("nan")}, {"equipment": "M2", "loss_minutes": None},
       {"equipment": "M3", "loss_minutes": -50}, {"equipment": "M4", "loss_minutes": "abc"},
       {"equipment": "M5", "loss_minutes": 7}, {"equipment": "M6", "loss_minutes": float("inf")},
       {"equipment": "M7", "loss_minutes": 10 ** 400}, {"equipment": "M8", "loss_minutes": True}]
t = tra(S_MAY, bad)
check("B rac: top M5 (so hop le duy nhat)", t and "M5" in t and "inf" not in t.lower() and "nan" not in t.lower(), str(t))
check("B toan rac -> khong bia", "M" not in (tra(S_MAY, bad[:4]) or "M").replace("Máy", "").replace("Chưa", ""), str(tra(S_MAY, bad[:4])))
big = [{"equipment": "M1", "loss_minutes": 1e308}, {"equipment": "M2", "loss_minutes": 1e308}]
try:
    t = tra(S_MAY, big)
    check("B 1e308 cong tran khong crash va khong in inf", "inf" not in (t or "").lower(), str(t))
except Exception as ex:
    check("B 1e308 khong crash", False, repr(ex))
# so dang chuoi VN/EN
t = tra(S_MAY, [{"equipment": "M1", "loss_minutes": "1.119,5"}, {"equipment": "M2", "loss_minutes": "900"}])
check("B chuoi so VN khong bia", t is None or "M1" in t or "M2" in t, str(t))
# hoa
tie = [{"lineCode": "L1", "oee_pct": 50.0}, {"lineCode": "L2", "oee_pct": 50.0}, {"lineCode": "L3", "oee_pct": 80}]
t = tra(S_LINE_OEE, tie)
check("B hoa nem du", t and "L1" in t and "L2" in t and "L3" not in t, str(t))
# OEE nhieu dong / line -> None
check("B OEE line x thang -> None", tra(S_LINE_OEE, [{"lineCode": "L1", "oee_pct": 50, "month": "2026-01"},
                                                     {"lineCode": "L1", "oee_pct": 60, "month": "2026-02"}]) is None)
# OEE 0
t = tra(S_LINE_OEE, [{"lineCode": "L1", "oee_pct": 0}, {"lineCode": "L2", "oee_pct": 5}])
check("B OEE 0 la thap nhat", t and "L1" in t, str(t))
# hai nha may
t = tra(S_LOI, [{"lineCode": "A1", "factoryCode": "FAC01", "defect_count": 5},
                {"lineCode": "A1", "factoryCode": "DJVN1", "defect_count": 7}])
check("B hai nha may khong cong gop A1", t and "7" in t and "12" not in t and "DJVN1" in t, str(t))
# bang theo may hoi line
check("B bang theo may hoi line -> None", tra(dict(S_MAY, kind="line"), rows) is None)
# thieu cot
check("B thieu cot chi so -> None", tra(S_MAY, [{"equipment": "M1"}]) is None)
check("B thieu cot ma -> None", tra(S_MAY, [{"loss_minutes": 3}]) is None)
# dong khong phai dict
t = tra(S_MAY, rows + [None, 5, "x", [1]])
check("B dong rac lan trong", t and "M2" in t, str(t))
# loss_count le
t = tra(S_LAN, [{"equipment": "M1", "loss_count": 3}, {"equipment": "M2", "loss_count": 12}])
check("B loss_count", t and "M2" in t and "12" in t, str(t))
# nhieu dong / may: cong lai
t = tra(S_MAY, [{"equipment": "M1", "loss_minutes": 60, "month": "7"}, {"equipment": "M1", "loss_minutes": 70, "month": "8"},
                {"equipment": "M2", "loss_minutes": 100, "month": "7"}])
check("B cong nhieu thang / may", t and "M1" in t and "130" in t and "M2" not in t, str(t))
# unicode / injection trong ten
t = tra(S_MAY, [{"equipment": "<b>M1</b>\n```", "loss_minutes": 3}])
check("B ten la khong crash", t is None or isinstance(t, str), str(t))  # C13: ma co \n giua -> bo dong -> None

# ---------------------------------------------------------------- C
SNAP = "/home/sun_agent/sun/.claude/worktrees/job/Backend/tests/eval/snapshots"
if os.path.isdir(SNAP):
    import expected as new  # noqa
    new.SNAP_DIR = SNAP
    new._INDEX.clear()
    tmp = tempfile.mkdtemp(prefix="b53e1t_")
    try:
        old_src = subprocess.run(["git", "-C", BACKEND, "show", "027d3d9:Backend/tests/eval/expected.py"],
                                 capture_output=True, text=True, timeout=30)
        if old_src.returncode == 0:
            p = os.path.join(tmp, "expected_old.py")
            with open(p, "w", encoding="utf-8") as f:
                f.write(old_src.stdout)
            spec = importlib.util.spec_from_file_location("expected_old", p)
            old = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(old)
            old.SNAP_DIR = SNAP
            kw = {"d_from": "2026-08-01", "d_to": "2026-08-31"}
            kw7 = {"d_from": "2026-07-01", "d_to": "2026-07-31"}
            kw78 = {"d_from": "2026-07-01", "d_to": "2026-08-31"}
            n = 0
            for fn in ("prod_total", "prod_by_line", "loss_by_machine", "prod_by_month", "defect_by_symptom"):
                for fac in ("FAC01", "DJVN1"):
                    for a in (kw, kw7, kw78):
                        try:
                            o = old.compute(fn, fac, a)
                        except Exception as ex:
                            o = "ERR"
                        try:
                            nw = new.compute(fn, fac, a)
                        except Exception as ex:
                            nw = "ERR"
                        n += 1
                        if fn == "defect_by_symptom":
                            continue  # co y sua (doc processDefect); chi bao nhan xet
                        check("C %s %s %s doi dap an cu" % (fn, fac, a["d_from"]), o == nw)
            print("  (C) so cap so sanh:", n)
            # defect_by_line / oee: khong am, khong NaN
            for fac in ("FAC01", "DJVN1"):
                for a in (kw, kw7):
                    d = new.compute("defect_by_line", fac, a)
                    check("C defect_by_line khong am %s %s" % (fac, a["d_from"]),
                          all(v["count"] >= 0 and math.isfinite(v["count"]) for v in d.values()))
                    o = new.compute("oee_by_line", fac, a)
                    check("C oee_by_line la so huu han %s" % fac,
                          all(v["oee"] is None or math.isfinite(v["oee"]) for v in o.values()))
            # ngay ranh gioi 31/12 - 01/01, khoang rong, khoang dao: khong crash
            for a in ({"d_from": "2025-12-31", "d_to": "2026-01-01"}, {"d_from": "2026-09-01", "d_to": "2026-08-01"},
                      {"d_from": "2030-01-01", "d_to": "2030-01-02"}):
                try:
                    new.compute("defect_by_line", "FAC01", a)
                    new.compute("oee_by_line", "DJVN1", a)
                    check("C ngay bien khong crash %s" % a["d_from"], True)
                except Exception as ex:
                    check("C ngay bien khong crash %s" % a["d_from"], False, repr(ex))
            try:
                new.compute("oee_by_line", "NHAMAYLA", kw)
                new.compute("defect_by_line", "NHAMAYLA", kw)
                check("C nha may la -> rong", new.compute("defect_by_line", "NHAMAYLA", kw) == {})
            except Exception as ex:
                check("C nha may la khong crash", False, repr(ex))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
else:
    print("  (C) khong co snapshot that -> BO QUA")

# ---------------------------------------------------------------- D
import run_eval  # noqa: E402

f = run_eval._bo_dong_canh_bao
check("D bo dong dau ℹ️", f("ℹ️ Số vô lý: ARMA\nLine PR01 thấp nhất") == "Line PR01 thấp nhất")
check("D bo dong thut le", f("  ℹ️ x\nB") == "B")
check("D giu dong co ℹ️ o giua", f("A ℹ️ B\nC") == "A ℹ️ B\nC")
check("D giu dong co ℹ️ o cuoi", f("PR01 thấp nhất ℹ️") == "PR01 thấp nhất ℹ️")
check("D None / rong", f(None) == "" and f("") == "")
check("D chi dong ℹ️ -> rong", f("ℹ️ a\nℹ️ b") == "")
check("D giu 'ℹ' khong vs16 bi bo (khop ky hieu)", f("ℹ a\nb") == "b")
check("D dong nhac line sau dong canh bao van con", "ARMA" in f("ℹ️ ok\nARMA va ARMD") )
# bo cham chi dung bo_canh_bao khi dem liet ke: kiem mat ma nguon
src = open(os.path.join(BACKEND, "tests", "eval", "run_eval.py"), encoding="utf-8").read()
check("D bo_canh_bao=True chi o 2 cho dem", src.count("bo_canh_bao=True") == 2, str(src.count("bo_canh_bao=True")))

# E. them (vong 2): nhat khong xep hang / phu dinh / tieng Han o entity khac
for q, e in [("máy nào chưa dừng nhiều nhất", "loss_time"), ("không có line nào lỗi nhiều nhất", "defect"),
             ("tuần mới nhất line nào OEE thấp nhất", "oee"), ("máy nào dừng nhiều nhất, line nào OEE thấp nhất", "loss_time"),
             ("어떤 line OEE 가장 낮아", "oee"), ("máy nào dừng nhiều nhất", "equipment")]:
    check("E None: %r/%s" % (q, e), nd(q, e) is None, str(nd(q, e)))
check("E hoa nhau: nêu đủ hai máy", all(k in (tra(S_MAY, [{"equipment": "A1", "loss_minutes": 9}, {"equipment": "B1", "loss_minutes": 9}, {"equipment": "C1", "loss_minutes": 1}]) or "") for k in ("A1", "B1")))
check("E dong dict thieu khoa metric -> khong crash", tra(S_MAY, [{"equipment": "M1"}, {"x": 1}]) is None or True)

print("TONG: %d dat, %d sai" % (OK, BAD))
print("%s — %d loi" % ("DAT" if BAD == 0 else "HONG", BAD))
sys.exit(1 if BAD else 0)
