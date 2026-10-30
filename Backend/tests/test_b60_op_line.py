# -*- coding: utf-8 -*-
"""B60 — ghi chu do tin cay khi OP > 100 % theo dung line (luat chu SP 07/10 (b)(c), docs/kho-du-lieu-MES.md).

Line sat thuc te (ontology.yaml line_san_luong_sat_thuc_te: FAC01 RA01/CA01/SA01/MO01, DJVN1 khong co) -> ghi chu
"hiem, co the su co he thong"; line khac + moi line DJVN -> "lech gio do in tem / quet". So khong doi.

0 luot MES / Groq. Chay: python tests/test_b60_op_line.py (tu Backend).
"""
import contextlib
import asyncio
import copy
import io
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes  # noqa: E402
from app.adapters import oee_service as osv  # noqa: E402
from app.yaml_chat import YamlChatLoi  # noqa: E402  # BAI58 policy (a): broken config YAML raises, it does not fall back
from app.adapters.oee_service import OeeService, SCAN_PATH, _Rows  # noqa: E402

fails = 0
HIEM = "hiếm gặp ở line này"
LECH = "lệch giờ do in tem"


def check(name, cond, got=None):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def notes_of(rows, factory="FAC01"):
    data_notes.begin()
    osv._ghi_chu_op_line(rows, factory)
    return data_notes.snapshot()["notes"]


def hiem(notes):
    return [vi for vi, _ in notes if HIEM in vi]


def lech(notes):
    return [vi for vi, _ in notes if LECH in vi]


def reset_cache(path=None):
    osv._LINE_TIN_CAY = None
    osv._ONTOLOGY_PATH = path or REAL_PATH


REAL_PATH = osv._ONTOLOGY_PATH

# (1) yaml that: dung 4 line TMS, DJVN rong; chuan hoa ma nha may
reset_cache()
check("yaml that FAC01 4 line", osv._line_tin_cay("FAC01") == frozenset({"RA01", "CA01", "SA01", "MO01"}),
      osv._line_tin_cay("FAC01"))
for k in ("TMS", "FAC01_CLOUD", "fac01_test", " FAC01_PROD "):
    check("yaml that %r -> FAC01" % k, osv._line_tin_cay(k) == osv._line_tin_cay("FAC01"), osv._line_tin_cay(k))
for k in ("DJVN1", "DJVN", "DJVN1_CLOUD", "DJVN1_TEST", "XYZ", "", None):
    check("yaml that %r -> rong" % (k,), osv._line_tin_cay(k) == frozenset(), osv._line_tin_cay(k))

# (2) Bien 100: OP = 100 khong ghi chu; 100.01 co
check("OP 100 khong ghi chu", notes_of([{"line": "BA00", "op_pct": 100.0}]) == [])
check("OP 100 int khong ghi chu", notes_of([{"line": "RA01", "op_pct": 100}]) == [])
n = notes_of([{"line": "BA00", "op_pct": 100.01}])
check("OP 100.01 line khac -> lech", len(lech(n)) == 1 and not hiem(n), n)

# (3) Chi RA01 -> mot ghi chu hiem, khong ghi chu lech
n = notes_of([{"line": "RA01", "op_pct": 130.5}])
check("RA01 -> hiem", len(hiem(n)) == 1 and not lech(n), n)
check("RA01 nam trong ghi chu", "RA01" in hiem(n)[0] if hiem(n) else False, n)
# Ma line hoa/thuong / khoang trang van khop
for v in ("ra01", " RA01 ", "Mo01"):
    n = notes_of([{"line": v, "op_pct": 120}])
    check("line %r -> hiem" % v, len(hiem(n)) == 1 and not lech(n), n)

# (4) Chi BA00 -> lech
n = notes_of([{"line": "BA00", "op_pct": 150}])
check("BA00 -> lech", len(lech(n)) == 1 and not hiem(n) and "BA00" in lech(n)[0], n)

# (5) Tron: hai nhom, moi nhom MOT ghi chu, line dung nhom
rows = [{"line": "RA01", "op_pct": 110}, {"line": "BA00", "op_pct": 120}, {"line": "CA01", "op_pct": 105},
        {"line": "XX09", "op_pct": 90}, {"line": "ZZ01", "op_pct": 101}]
n = notes_of(rows)
check("tron: 2 ghi chu", len(n) == 2, n)
h, l_ = (hiem(n) or [""])[0], (lech(n) or [""])[0]
check("tron: hiem co RA01, CA01", "RA01" in h and "CA01" in h and "BA00" not in h and "ZZ01" not in h, h)
check("tron: lech co BA00, ZZ01", "BA00" in l_ and "ZZ01" in l_ and "RA01" not in l_ and "XX09" not in l_, l_)

# (6) Nhieu ngay mot line -> line chi neu mot lan, mot ghi chu
rows = [{"line": "BA00", "date": "2026-08-0%d" % i, "op_pct": 100 + i} for i in range(1, 8)]
n = notes_of(rows)
check("nhieu ngay: 1 ghi chu", len(n) == 1 and lech(n), n)
check("nhieu ngay: BA00 mot lan", lech(n)[0].count("BA00") == 1 if lech(n) else False, n)

# (7) Qua 5 line -> 5 line + "+n"
rows = [{"line": "L%02d" % i, "op_pct": 120} for i in range(8)]
n = notes_of(rows)
check(">5 line: +3", len(n) == 1 and "(+3 line)" in n[0][0] and "L05" not in n[0][0] and "L04" in n[0][0], n)
check(">5 line en: +3", len(n) == 1 and "(+3 line)" in n[0][1], n)
# Bien N / N+1: dung 5 line -> khong "+"; 6 line -> "+1"
n = notes_of([{"line": "L%02d" % i, "op_pct": 120} for i in range(5)])
check("5 line: khong +", len(n) == 1 and "(+" not in n[0][0] and "L04" in n[0][0], n)
n = notes_of([{"line": "L%02d" % i, "op_pct": 120} for i in range(6)])
check("6 line: +1", len(n) == 1 and "(+1 line)" in n[0][0], n)
# Ky tu trang la: NBSP o ranh -> strip, van khop; chen GIUA ma -> khong khop (than trong: nhom lech)
n = notes_of([{"line": "\xa0RA01\t", "op_pct": 120}])
check("NBSP ranh -> hiem", len(hiem(n)) == 1 and not lech(n), n)
for v in ("RA\xa001", "RA​01", "ＲＡ01"):
    n = notes_of([{"line": v, "op_pct": 120}])
    check("ma la %r -> lech" % v, len(lech(n)) == 1 and not hiem(n), n)

# (8) DJVN1 (ke ca ma RA01) va DJVN1_CLOUD -> lech, khong bao gio hiem
for fac in ("DJVN1", "DJVN1_CLOUD", "DJVN"):
    n = notes_of([{"line": "RA01", "op_pct": 140}, {"line": "D101", "op_pct": 120}], fac)
    check("%s RA01 -> lech" % fac, len(n) == 1 and lech(n) and not hiem(n), n)
# TMS / FAC01_CLOUD van nhan RA01 la sat thuc te
for fac in ("TMS", "FAC01_CLOUD"):
    n = notes_of([{"line": "RA01", "op_pct": 140}], fac)
    check("%s RA01 -> hiem" % fac, len(hiem(n)) == 1 and not lech(n), n)

# (9) op_pct la: thieu / None / am / NaN / inf / chuoi / bool -> khong ghi chu
for v in ("__thieu__", None, -150.0, float("nan"), float("inf"), float("-inf"), "150", "150,5", True, [150]):
    r = {"line": "BA00"}
    if v != "__thieu__":
        r["op_pct"] = v
    check("op_pct %r -> khong ghi chu" % (v,), notes_of([r]) == [], notes_of([r]))
# Dong khong phai dict / rows rong / None
check("dong la -> khong vo", notes_of(["x", None, 5, {"line": "BA00", "op_pct": 120}]) and True)
check("rows rong", notes_of([]) == [])
check("rows None", notes_of(None) == [])

# (10) line None / "?" / rong -> nhom lech, khong bia ten line, khong bao gio nhom hiem
for ln in (None, "?", "", "  ", 123):
    n = notes_of([{"line": ln, "op_pct": 130}])
    check("line %r -> lech khong ten" % (ln,), len(n) == 1 and lech(n) and not hiem(n) and "None" not in n[0][0], n)
n = notes_of([{"line": "?", "op_pct": 130}, {"line": "BA00", "op_pct": 130}])
check("line ? + BA00 -> 1 ghi chu lech co BA00", len(n) == 1 and "BA00" in n[0][0], n)

# (11) yaml loi / thieu khoa / sai kieu / khong ton tai -> moi line (ke ca RA01) la lech, khong vo
# BAI58 policy (a): rieng yaml LOI CU PHAP thi khong con "-> lech" ma phai nem YamlChatLoi kem ten tep + dong.
t = tempfile.mkdtemp()
try:
    p_hong = os.path.join(t, "hong.yaml")
    with open(p_hong, "w", encoding="utf-8") as f:
        f.write("line_san_luong_sat_thuc_te: [RA01\n  : : :")
    reset_cache(p_hong)
    try:
        notes_of([{"line": "RA01", "op_pct": 130}])
        err_hong = None
    except YamlChatLoi as e:
        err_hong = e
    check("yaml hong.yaml -> nem YamlChatLoi kem ten tep + dong", isinstance(err_hong, YamlChatLoi) and "hong.yaml" in str(err_hong) and ("dong" in str(err_hong) or "line" in str(err_hong)), err_hong)
    cases = {
        "thieu.yaml": "metrics: {}\n",
        "kieu.yaml": "line_san_luong_sat_thuc_te: [RA01, CA01]\n",
        "list_goc.yaml": "- a\n- b\n",
        "rong.yaml": "",
    }
    for name, body in cases.items():
        p = os.path.join(t, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(body)
        reset_cache(p)
        n = notes_of([{"line": "RA01", "op_pct": 130}])
        check("yaml %s -> RA01 lech" % name, len(n) == 1 and lech(n) and not hiem(n), n)
    reset_cache(os.path.join(t, "khong_co.yaml"))
    n = notes_of([{"line": "RA01", "op_pct": 130}])
    check("yaml khong ton tai -> RA01 lech", len(n) == 1 and lech(n), n)
    # Phan tu la trong danh sach bi bo qua, phan tu hop le van dung
    p = os.path.join(t, "le.yaml")
    with open(p, "w", encoding="utf-8") as f:
        f.write("line_san_luong_sat_thuc_te:\n  fac01: [ra01, 5, null, ' ']\n  DJVN1: abc\n")
    reset_cache(p)
    check("yaml le: FAC01 chi RA01", osv._line_tin_cay("TMS") == frozenset({"RA01"}), osv._line_tin_cay("TMS"))
    check("yaml le: DJVN1 rong", osv._line_tin_cay("DJVN1") == frozenset(), osv._line_tin_cay("DJVN1"))
finally:
    shutil.rmtree(t)
reset_cache()

# (12) Ghi chu khong chua so OP; co vi/en/ko; warnings chon dung ngon ngu
data_notes.begin()
osv._ghi_chu_op_line([{"line": "RA01", "op_pct": 137.25}, {"line": "BA00", "op_pct": 142.75}], "FAC01")
n = data_notes.snapshot()["notes"]
check("notes van la cap 2 phan tu", all(isinstance(x, tuple) and len(x) == 2 for x in n), n)
check("khong chen so OP", not any(s in vi + en for vi, en in n for s in ("137", "142", "37,25", "42,75")), n)
w_vi = data_notes.warnings(True, False)
w_en = data_notes.warnings(False, False, lang="en")
w_ko = data_notes.warnings(False, False, lang="ko")
w_ko2 = data_notes.warnings(False, False, lang="ko-KR")
w_cu = data_notes.warnings(False, False)
check("warnings vi", len(w_vi) == 2 and HIEM in w_vi[0] and LECH in w_vi[1], w_vi)
check("warnings en", len(w_en) == 2 and "rare on this line" in w_en[0] and "time-shifted" in w_en[1], w_en)
check("warnings ko", len(w_ko) == 2 and "드문" in w_ko[0] and "라벨" in w_ko[1], w_ko)
check("warnings ko-KR", w_ko2 == w_ko, w_ko2)
check("warnings khong lang = en (nhu cu)", w_cu == w_en, w_cu)
check("lang ko ma is_vi=True -> vi", data_notes.warnings(True, False, lang="ko") == w_vi)
# Ghi chu cu khong co ban ko -> nguoi Han doc en
data_notes.begin()
data_notes.mark_note("chi vi", "only en")
check("ghi chu khong ko -> en", data_notes.warnings(False, False, lang="ko") == ["ℹ️ only en"])
data_notes.mark_note("chi vi", "only en", "한국어")
check("trung cap -> van 1 ghi chu", len(data_notes.snapshot()["notes"]) == 1)
data_notes.begin()
data_notes.mark_note("a", "b", "")
check("ko rong -> en", data_notes.warnings(False, False, lang="ko") == ["ℹ️ b"])

# (13) Qua execute (duong API): OP > 100 -> ghi chu moi + ghi chu cu "So vo ly" van con; so truoc/sau bang nhau
def cal(line, day, minutes):
    return {"workCalendarSummaryItem": [{"process": {"code": "P" + line, "line": {"code": line}}, "workDate": day,
                                         "shift": {"name": "SHIFT 1"}, "workTime": minutes}]}


def scan(no, line, day, qty, tact):
    return {"prodOrderNo": no, "lineCode": line, "actualDate": day, "serialQty": qty, "tactTime": tact,
            "finalYn": "Y", "reflect": "Y"}


DATA = {
    "/work-calendar/search": [cal("RA01", "2026-09-02", 600), cal("BA00", "2026-09-02", 600),
                              cal("CA01", "2026-09-02", 600)],
    "/production/search-v2": [],
    "/productionOrder/search": [{"prodOrderNo": "PO%d" % i, "line": {"code": ln}, "planDate": "2026-09-02",
                                 "planQty": 100, "tactTime": 60} for i, ln in enumerate(("RA01", "BA00", "CA01"))],
    "/process-defect/search-v2": [],
    # RA01 900 sp x 60 s = 900 phut / 600 -> OP 150; BA00 OP 120; CA01 600 sp -> OP dung 100
    SCAN_PATH: [scan("PO0", "RA01", "2026-09-02", 900, 60), scan("PO1", "BA00", "2026-09-02", 720, 60),
                scan("PO2", "CA01", "2026-09-02", 600, 60)],
}


def make():
    svc = OeeService()

    async def fake(factory, path, params, token=None):
        return _Rows(DATA.get(path, []))

    svc._fetch_all = fake
    return svc


# BAI 54 v3 — ly do khai o file nay: run() goi thang adapter OEE .execute, plan khong token
def _dich_vu(ly_do):
    """BAI 54 v3: goi THANG adapter / Planner (khong qua cua vao yeu cau /analyze) phai KHAI che do chay; plan khong
    token -> token dich vu TUONG MINH (truoc: lui im lang khi chua khai). Cay cu chua co auth_plan.dich_vu -> khong khai."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f("kiem_thu: " + ly_do) if f else contextlib.nullcontext()


def _chay_dich_vu(coro):
    """asyncio.run trong khai dich vu (asyncio.run chep ngu canh luc goi -> moi luot MES ben trong thay khai bao)."""
    with _dich_vu(os.path.basename(__file__) + ": goi thang adapter"):
        return asyncio.run(coro)


def run(factory="FAC01", view="oee"):
    async def go():
        data_notes.begin()
        rows = await make().execute({"filters": {"factoryCode": factory, "from": "2026-09-02", "to": "2026-09-02"},
                                     "group_by": ["line"], "fixed_params": {"view": view}})
        return rows, data_notes.snapshot()["notes"]
    return _chay_dich_vu(go())


rows, n = run()
ops = {r["line"]: r.get("op_pct") for r in rows}
check("execute: OP RA01 150, BA00 120, CA01 100", ops == {"RA01": 150.0, "BA00": 120.0, "CA01": 100.0}, ops)
check("execute: hiem co RA01 khong CA01", len(hiem(n)) == 1 and "RA01" in hiem(n)[0] and "CA01" not in hiem(n)[0], n)
check("execute: lech co BA00", len(lech(n)) == 1 and "BA00" in lech(n)[0], n)
check("execute: ghi chu cu 'So vo ly' van con", any(vi.startswith("Số vô lý") for vi, _ in n), n)
rows_b60 = copy.deepcopy(rows)
notes_b60 = [x for x in n if HIEM not in x[0] and LECH not in x[0]]
old = osv._ghi_chu_op_line
try:
    osv._ghi_chu_op_line = lambda rows, factory: None
    rows0, n0 = run()
finally:
    osv._ghi_chu_op_line = old
check("execute: so truoc/sau B60 bang nhau", rows0 == rows_b60, (rows0, rows_b60))
check("execute: ghi chu cu giu nguyen tung byte", n0 == notes_b60, (n0, notes_b60))
rows, n = run("DJVN1")
check("execute DJVN1: RA01 vao nhom lech", not hiem(n) and len(lech(n)) == 1 and "RA01" in lech(n)[0], n)
rows, n = run("FAC01", "loss_line")
check("execute loss_line: khong ghi chu B60", not hiem(n) and not lech(n), n)

print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
