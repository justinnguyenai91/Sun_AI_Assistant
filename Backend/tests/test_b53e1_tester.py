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
from app.planner import hieu_cau as _hc  # noqa: E402

_TOOL = {"production": "san_luong", "loss_time": "dung_may", "defect": "loi", "oee": "oee"}


def _khung(cau, chi_so, chieu=None, nguyen_van=None, entity="production",
           so_luong=None, phu_dinh=False, pham_vi=None, doi_tuong=None, chua_hieu=None):
    # Frame as the LLM would fill it for this question, validated by kiem_khung (E574).
    # Extra fields are the ticket fields the live path carries (E312): a stated
    # count span, a negation flag, a scope, a named object, or an unmapped
    # scope / object span (symptom / cause no ontology scope key covers).
    khung = {"loai_cau": "data"}
    if chi_so:
        khung["chi_so"] = list(chi_so)
    if chieu:
        _sx = {"chieu": chieu, "nguyen_van": nguyen_van}
        if so_luong:
            _sx["so_luong_nguyen_van"] = so_luong
        khung["sap_xep"] = _sx
    if pham_vi:
        khung["pham_vi"] = pham_vi
    if doi_tuong:
        khung["doi_tuong"] = doi_tuong
    if chua_hieu:
        khung["chua_hieu"] = chua_hieu
    _obj = {"kind": "data", "tool": _TOOL.get(entity, "san_luong"), "args": {}, "khung": khung}
    if phu_dinh:
        _obj["phep_tinh"] = {"phu_dinh": True}
    return _hc.kiem_khung(_obj, cau, {}) or {}


def _spec(mod, cau, chi_so, chieu, nguyen_van, entity="production", group_by=None,
          so_luong=None, phu_dinh=False, pham_vi=None, doi_tuong=None, chua_hieu=None):
    plan = {"khung": _khung(cau, chi_so, chieu, nguyen_van, entity, so_luong, phu_dinh,
                           pham_vi, doi_tuong, chua_hieu)}
    if group_by:
        plan["args"] = {"group_by": list(group_by)}
    return mod.nhan_dien_tu_phieu(plan, entity)


# Superlative words the frame keeps (nguyen_van must be a substring of the question).
_SIEU = ("nhiều lần nhất", "nhieu lan nhat", "nhiều nhất", "nhieu nhat", "lâu nhất", "lau nhat",
         "thấp nhất", "thap nhat", "cao nhất", "cao nhat", "tốt nhất", "tot nhat",
         "kém nhất", "kem nhat", "ít nhất", "it nhat", "mới nhất", "moi nhat",
         "most times", "longest", "lowest", "highest", "most", "best", "least", "newest")
_MIN = ("thấp nhất", "thap nhat", "ít nhất", "it nhat", "kém nhất", "kem nhat", "lowest", "least")


def _nv(cau):
    # Case-insensitive match, but return the question's own slice (substring rule).
    if not cau:
        return None
    low = cau.lower()
    for w in _SIEU:
        i = low.find(w)
        if i >= 0:
            return cau[i:i + len(w)]
    return None


# (cau, entity) rows that are not top-1 questions: no ranking frame at all.
_KHONG_XEP = {
    ("máy nào dừng mới nhất?", "loss_time"), ("máy nào dừng ít nhất 3 ngày?", "loss_time"),
    ("máy nào dừng nhất định?", "loss_time"), ("line nào thống nhất OEE?", "oee"),
    ("line nào OEE thấp nhất và cao nhất", "oee"), ("máy nào dừng nhiều nhất tại sao", "loss_time"),
    ("", "oee"), (None, "oee"), ("   ", "defect"),
}
# (cau, entity) -> (chi_so, chieu, nguyen_van, group_by) for want-None rows that
# still carry a ranking frame on the live path (rule-based None, or CAN-S2).
_KHUNG_NONE = {
    ("line nào lỗi ít nhất", "defect"): (["defect_count"], "tang", "ít nhất", None),
    ("máy nào dừng ít nhất", "loss_time"): (["loss_minutes"], "tang", "ít nhất", None),
    ("nhà máy nào dừng nhiều nhất", "loss_time"): (["loss_minutes"], "giam", "nhiều nhất", ["factory"]),
    ("máy nào dừng nhiều nhất?", "production"): (["loss_minutes"], "giam", "nhiều nhất", None),
    ("máy nào dừng nhiều nhất?", None): (["loss_minutes"], "giam", "nhiều nhất", None),
    ("máy nào lỗi nhiều nhất?", "defect"): (["defect_count"], "giam", "nhiều nhất", ["equipment"]),
    ("máy nào OEE thấp nhất?", "oee"): (["oee"], "tang", "thấp nhất", ["equipment"]),
    # CAN-S2: the frame yields a spec the old parser refused (limit ignored).
    ("máy nào không dừng nhiều nhất?", "loss_time"): (["loss_minutes"], "giam", "nhiều nhất", ["equipment"]),
    ("which machine did not stop the most?", "loss_time"): (["loss_minutes"], "giam", "most", ["equipment"]),
    ("which machine never stopped the most", "loss_time"): (["loss_minutes"], "giam", "most", ["equipment"]),
    ("máy nào dừng nhiều nhất line PR01", "loss_time"): (["loss_minutes"], "giam", "nhiều nhất", ["equipment"]),
    ("line nào lỗi nhiều nhất do trầy xước", "defect"): (["defect_count"], "giam", "nhiều nhất", None),
    ("line nào OEE thấp nhất top 3", "oee"): (["oee"], "tang", "thấp nhất", None),
    ("máy nào dừng nhiều lần nhất và lâu nhất", "loss_time"): (["loss_minutes", "loss_count"], "giam", "lâu nhất", ["equipment"]),
    ("máy nào chưa dừng nhiều nhất", "loss_time"): (["loss_minutes"], "giam", "nhiều nhất", ["equipment"]),
    ("không có line nào lỗi nhiều nhất", "defect"): (["defect_count"], "giam", "nhiều nhất", None),
    ("máy nào dừng nhiều nhất, line nào OEE thấp nhất", "loss_time"): (["loss_minutes", "oee"], "giam", "nhiều nhất", None),
}
# Rows whose old expectation cannot be met on the live path (kept as live checks).
_CAN_S2_A = {
    ("máy nào không dừng nhiều nhất?", "loss_time"),
    ("which machine did not stop the most?", "loss_time"),
    ("which machine never stopped the most", "loss_time"),
    ("máy nào dừng nhiều nhất line PR01", "loss_time"),
    ("line nào lỗi nhiều nhất do trầy xước", "defect"),
    ("line nào OEE thấp nhất top 3", "oee"),
    ("máy nào dừng nhiều lần nhất và lâu nhất", "loss_time"),
    ("máy nào chưa dừng nhiều nhất", "loss_time"),
    ("không có line nào lỗi nhiều nhất", "defect"),
}
_CHI_TU_METRIC = {"loss_minutes": "loss_minutes", "loss_count": "loss_count",
                  "defect_count": "defect_count", "oee_pct": "oee"}
# E312: extra ticket fields per CAN-S2 row (the live frame for that question).
# Symptom / cause have no ontology pham_vi key, so the frame carries the span
# as chua_hieu loai pham_vi (unmapped scope span).
_KHUNG_THEM = {
    ("máy nào không dừng nhiều nhất?", "loss_time"): {"phu_dinh": True},
    ("which machine did not stop the most?", "loss_time"): {"phu_dinh": True},
    ("which machine never stopped the most", "loss_time"): {"phu_dinh": True},
    ("máy nào dừng nhiều nhất line PR01", "loss_time"): {
        "doi_tuong": [{"nguyen_van": "PR01", "loai": "line"}]},
    ("line nào lỗi nhiều nhất do trầy xước", "defect"): {
        "chua_hieu": [{"nguyen_van": "trầy xước", "loai": "pham_vi"}]},
    ("line nào OEE thấp nhất top 3", "oee"): {"so_luong": "top 3"},
    ("máy nào chưa dừng nhiều nhất", "loss_time"): {"phu_dinh": True},
    ("không có line nào lỗi nhiều nhất", "defect"): {"phu_dinh": True},
}
_METRIC_TU_ENTITY = {"loss_time": "loss_minutes", "defect": "defect_count", "oee": "oee_pct"}


def _chi(cau, ent):
    c = cau or ""
    if ent == "loss_time":
        return ["loss_count"] if ("lần" in c or "lan" in c or "times" in c) else ["loss_minutes"]
    if ent == "defect":
        return ["defect_percent"] if ("tỷ lệ" in c or "ty le" in c) else ["defect_count"]
    if ent == "oee":
        return ["oa_pct"] if "OA" in c else ["oee"]
    return None


def _nhom(cau, ent):
    c = (cau or "").lower()
    if any(w in c for w in ("máy", "may", "machine", "equipment", "thiết bị", "thiet bi")):
        return ["equipment"]
    if "line" in c:
        return ["line"]
    if "nhà máy" in c or "nha may" in c:
        return ["factory"]
    return None


def _frame(cau, ent, want):
    # The frame the LLM would fill for this (question, entity, want) row (E574).
    if want is not None:
        kind, order, metric = want
        return ([_CHI_TU_METRIC[metric]], "tang" if order == "asc" else "giam", _nv(cau),
                ["equipment"] if kind == "equipment" else ["line"] if kind == "line" else None)
    key = (cau, ent)
    if key in _KHONG_XEP:
        return None
    if key in _KHUNG_NONE:
        return _KHUNG_NONE[key]
    chi = _chi(cau, ent)
    if chi is None:
        return None
    return (chi, "tang" if any(w in (cau or "").lower() for w in _MIN) else "giam", _nv(cau), _nhom(cau, ent))


def _spec_nhan(cau, ent, want, mod=None):
    m = mod or C
    fr = _frame(cau, ent, want)
    if fr is None:
        khung = _hc.kiem_khung({"kind": "data", "tool": _TOOL.get(ent or "production", "san_luong"),
                                "args": {}, "khung": {"loai_cau": "data"}}, cau or "", {}) or {}
        plan = {"khung": khung}
    else:
        chi_so, chieu, nv, group_by = fr
        plan = {"khung": _khung(cau or "", chi_so, chieu, nv, ent or "production",
                               **_KHUNG_THEM.get((cau, ent), {}))}
        if group_by:
            plan["args"] = {"group_by": list(group_by)}
    return m.nhan_dien_tu_phieu(plan, ent)

OK = BAD = 0


def check(ten, cond, chi_tiet=""):
    global OK, BAD
    if cond:
        OK += 1
    else:
        BAD += 1
        print("  SAI:", ten, chi_tiet)


def nd(q, e, want=None):
    return _spec_nhan(q, e, want)


# ---------------------------------------------------------------- A
# E312 retired (harness-only: entity mismatch, valid Korean-mixed top questions
# the old parser over-rejected, length-guard case tested only the deleted parser).
for q, e in [
    ("máy nào dừng mới nhất?", "loss_time"), ("máy nào dừng ít nhất 3 ngày?", "loss_time"),
    ("máy nào dừng nhất định?", "loss_time"), ("line nào thống nhất OEE?", "oee"),
    ("máy nào không dừng nhiều nhất?", "loss_time"), ("which machine did not stop the most?", "loss_time"),
    ("which machine never stopped the most", "loss_time"),
    ("line nào OEE thấp nhất và cao nhất", "oee"), ("line nào lỗi ít nhất", "defect"),
    ("máy nào dừng ít nhất", "loss_time"), ("nhà máy nào dừng nhiều nhất", "loss_time"),
    ("máy nào dừng nhiều nhất line PR01", "loss_time"), ("line nào lỗi nhiều nhất do trầy xước", "defect"),
    ("line nào OEE thấp nhất top 3", "oee"), ("", "oee"), (None, "oee"), ("   ", "defect"),
    ("máy nào dừng nhiều nhất?", "production"), ("máy nào dừng nhiều nhất?", None),
    ("máy nào lỗi nhiều nhất?", "defect"), ("máy nào OEE thấp nhất?", "oee"),
    ("máy nào dừng nhiều nhất tại sao", "loss_time"),
    ("máy nào dừng nhiều lần nhất và lâu nhất", "loss_time"),
]:
    check("A%s None: %r/%s" % (" CAN-S2" if (q, e) in _CAN_S2_A else "", q, e), nd(q, e) is None, str(nd(q, e)))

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
    r = nd(q, e, (kind, order, _METRIC_TU_ENTITY[e]))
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
# E312 retired 2 rows: "tuan moi nhat ..." (valid top-1 question) and one Korean top question.
for q, e in [("máy nào chưa dừng nhiều nhất", "loss_time"), ("không có line nào lỗi nhiều nhất", "defect"),
             ("máy nào dừng nhiều nhất, line nào OEE thấp nhất", "loss_time"),
             ("máy nào dừng nhiều nhất", "equipment")]: 
    check("E%s None: %r/%s" % (" CAN-S2" if (q, e) in _CAN_S2_A else "", q, e), nd(q, e) is None, str(nd(q, e)))
check("E hoa nhau: nêu đủ hai máy", all(k in (tra(S_MAY, [{"equipment": "A1", "loss_minutes": 9}, {"equipment": "B1", "loss_minutes": 9}, {"equipment": "C1", "loss_minutes": 1}]) or "") for k in ("A1", "B1")))
check("E dong dict thieu khoa metric -> khong crash", tra(S_MAY, [{"equipment": "M1"}, {"x": 1}]) is None or True)

print("TONG: %d dat, %d sai" % (OK, BAD))
print("%s — %d loi" % ("DAT" if BAD == 0 else "HONG", BAD))
sys.exit(1 if BAD else 0)
