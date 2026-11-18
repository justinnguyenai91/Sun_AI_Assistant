# -*- coding: utf-8 -*-
"""B53b5 — "line nao thap nhat so voi ke hoach" tren bang COMPUTED (plan_qty / actual_production_qty).

Truoc B53b5 chi_ra_top chi doc totalPlanQty/planQty va totalActualQty/actualQty -> bang computed
(H05.4, H06.3) ra None -> LLM liet ke ca bang. Bo nay:

A. Rows computed THAT chep tu eval_20261007_205312.json (H05, results[3].raw.planner_result.data) va
   eval_20261007_205338.json (H06, results[2]...) trong worktree job: vi/en thap nhat -> CA01 82,24% /
   PR01 28,42%; cao nhat -> SA01 100% / ARMD 99,41%; san luong cao/thap nhat.
B. Bang nhau hang 1 sau lam tron 2 chu so -> neu du cac line.
C. Tron ten cot giua cac dong, ten cu duoc uu tien, plan_qty = 0 bo line + ghi chu, line x thang cong
   theo line (cong tu, cong mau), so khong huu han / chuoi so, "giam" tren bang computed theo thang.
D. Giu nguyen hanh vi cu (None): top 3, oee / loi / yield, locale ko, "chua dat ... nhieu nhat",
   bang chi co cot % san (khong co tu / mau).
E. Qua /analyze (MES / Groq / Redis gia, planner.execute gia tra rows computed): chat_text tat dinh,
   0 luot LLM nhan xet, co bang cat = False; ke hoach co limit -> LLM; hoi tren bang cu (about_result).
F. Dot bien chep chi_ra_top.py vao tempfile.mkdtemp(): bo "plan_qty" -> A va E do; dao min/max trong
   _chon -> A do.

Chay:  python tests/test_b53b5_cot_computed.py   (tu thu muc Backend). Khong goi Groq / MES / Redis / DB that.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio  # noqa: F401
import copy
import importlib.util
import io
import json
import logging
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b53b5"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB53b5-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b53b5:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from fastapi.testclient import TestClient  # noqa: E402

import app.ai as ai_pkg  # noqa: E402
from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import chi_ra_top as crt  # noqa: E402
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


# E312: extra ticket fields per CAN-S2 row of phan_d (the live frame).
_D1_THEM = {
    "top 3 line đạt kế hoạch thấp nhất": {"so_luong": "top 3"},
    "line nào chưa đạt kế hoạch nhiều nhất?": {"phu_dinh": True},
    "which line missed the plan the most?": {"phu_dinh": True},
}
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
import _fake_selector as fs  # noqa: E402  (E158: nhan dien cuoc goi selector cua che do phieu)
import _ticket as tk  # noqa: E402  (E158: dung phieu dung dang prod)

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ============================================================================ du lieu that (eval 07/10)
# H05 (TMS 2026-08, "line nào thấp nhất so với kế hoạch?"): chep nguyen 5 dong planner_result.data.
H05 = [
    {"lineCode": "BA00", "actual_production_qty": 6776.0, "plan_qty": 6800.0, "plan_attainment_percent": 99.65,
     "oa_pct": 100.0, "op_pct": 460.96, "oq_pct": 100.0, "oee_pct": 460.96, "factoryCode": "TMS"},
    {"lineCode": "CA01", "actual_production_qty": 10160.0, "plan_qty": 12354.0, "plan_attainment_percent": 82.24,
     "oa_pct": 86.25, "op_pct": 86.78, "oq_pct": 99.85, "oee_pct": 74.74, "factoryCode": "TMS"},
    {"lineCode": "MO01", "actual_production_qty": 10897.0, "plan_qty": 13064.0, "plan_attainment_percent": 83.41,
     "oa_pct": 96.58, "op_pct": 81.4, "oq_pct": 97.13, "oee_pct": 76.35, "factoryCode": "TMS"},
    {"lineCode": "RA01", "actual_production_qty": 11684.0, "plan_qty": 12552.0, "plan_attainment_percent": 93.08,
     "oa_pct": 88.52, "op_pct": 96.5, "oq_pct": 99.74, "oee_pct": 85.2, "factoryCode": "TMS"},
    {"lineCode": "SA01", "actual_production_qty": 10636.0, "plan_qty": 10636.0, "plan_attainment_percent": 100.0,
     "oa_pct": 99.62, "op_pct": 90.98, "oq_pct": 99.78, "oee_pct": 90.44, "factoryCode": "TMS"},
]
# H06 (DJVN 2026-07, "line nào đạt kế hoạch thấp nhất?"): 16 dong; chi chep cot line / san luong / ke hoach /
# % dat (cot OEE khong dung o day).
_H06 = [("ARMA", 5433, 5514, 98.53), ("ARMB", 29843, 30203, 98.81), ("ARMC", 78846, 79554, 99.11),
        ("ARMD", 56262, 56597, 99.41), ("ARME", 14865, 15279, 97.29), ("ASSA", 5479, 5839, 93.83),
        ("ASSB", 100341, 107353, 93.47), ("ASSC", 7348, 8212, 89.48), ("ASSD", 76510, 81399, 93.99),
        ("BA01", 133103, 137880, 96.54), ("BA02", 92821, 99205, 93.56), ("FC01", 318725, 367401, 86.75),
        ("GL01", 17970, 34660, 51.85), ("MAG1", 119216, 372752, 31.98), ("PR01", 3060300, 10766298, 28.42),
        ("SH01", 189078, 244964, 77.19)]
H06 = [{"lineCode": m, "actual_production_qty": float(a), "plan_qty": float(p), "plan_attainment_percent": pct,
        "factoryCode": "DJVN"} for m, a, p, pct in _H06]
MA_H05 = {r["lineCode"]: "" for r in H05}
MA_H06 = {r["lineCode"]: "" for r in H06}
# Ke hoach that cua H05 (decision trong json eval) -> planner gia tra dung khuon nay
DECISION_H05 = {"type": "computed", "entity": "production", "action": "statistic", "group_by": ["line"],
                "filters": {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-31"},
                "metrics": ["plan_qty", "plan_attainment_percent"],
                "base_metrics": ["plan_qty", "actual_production_qty"],
                "steps": [{"template_metric": "plan_qty", "entity": "production", "as": "plan_qty"},
                          {"template_metric": "actual_production_qty", "entity": "production",
                           "as": "actual_production_qty"}],
                "formula": [{"metric": "plan_attainment_percent"}], "viz": "table"}


def chi_mot(text, top, ma):
    """Loi van nhac `top` va KHONG nhac ma line nao khac."""
    t = str(text or "")
    return top in t and not any(k in t for k in ma if k != top)


# Question -> (chi_so, chieu, nguyen_van): the ranking frame the LLM fills (E574).
_KHUNG_CAU = {
    "line nào thấp nhất so với kế hoạch?": (["plan_attainment_percent"], "tang", "thấp nhất"),
    "line nào đạt kế hoạch thấp nhất?": (["plan_attainment_percent"], "tang", "thấp nhất"),
    "which line has the lowest plan achievement?": (["plan_attainment_percent"], "tang", "lowest"),
    "line nào đạt kế hoạch cao nhất?": (["plan_attainment_percent"], "giam", "cao nhất"),
    "which line has the highest plan achievement?": (["plan_attainment_percent"], "giam", "highest"),
    "line nào có sản lượng cao nhất?": (["actual_production_qty"], "giam", "cao nhất"),
    "line nào sản lượng thấp nhất?": (["actual_production_qty"], "tang", "thấp nhất"),
    "line nào giảm nhiều nhất?": (["variance_qty"], "giam", "nhiều nhất"),
}


def hoi(cau, rows, loc="vi", mod=None, ky=None):
    m = mod or crt
    chi_so, chieu, nv = _KHUNG_CAU[cau]
    return m.tra_loi(_spec(m, cau, chi_so, chieu, nv), copy.deepcopy(rows), loc, ky=ky)


# ============================================================================ A. so dap an tren rows that
def _kiem_a(mod=None):
    """[(ten, dat?)] — dung chung cho phan A va dot bien F."""
    out = []
    t = hoi("line nào thấp nhất so với kế hoạch?", H05, mod=mod)
    out.append(("A1 H05 vi thap nhat -> CA01 82,24%% (%s)" % t,
                bool(t) and chi_mot(t, "CA01", MA_H05) and "82,24%" in t and "10.160" in t and "12.354" in t))
    t = hoi("line nào đạt kế hoạch thấp nhất?", H05, mod=mod)
    out.append(("A2 H05 'dat ke hoach thap nhat' -> CA01 (%s)" % t, bool(t) and chi_mot(t, "CA01", MA_H05)
                and "82,24%" in t))
    t = hoi("which line has the lowest plan achievement?", H05, "en", mod=mod)
    out.append(("A3 H05 en -> CA01 82.24%% (%s)" % t, bool(t) and chi_mot(t, "CA01", MA_H05) and "82.24%" in t))
    t = hoi("line nào đạt kế hoạch thấp nhất?", H06, mod=mod)
    out.append(("A4 H06 vi -> PR01 28,42%% (%s)" % t, bool(t) and chi_mot(t, "PR01", MA_H06) and "28,42%" in t))
    t = hoi("line nào thấp nhất so với kế hoạch?", H06, mod=mod)
    out.append(("A5 H06 'so voi ke hoach' -> PR01 (%s)" % t, bool(t) and chi_mot(t, "PR01", MA_H06)))
    t = hoi("which line has the lowest plan achievement?", H06, "en", mod=mod)
    out.append(("A6 H06 en -> PR01 28.42%% (%s)" % t, bool(t) and chi_mot(t, "PR01", MA_H06) and "28.42%" in t))
    t = hoi("line nào đạt kế hoạch cao nhất?", H05, mod=mod)
    out.append(("A7 H05 cao nhat -> SA01 100,00%% (%s)" % t, bool(t) and chi_mot(t, "SA01", MA_H05)
                and "100,00%" in t))
    t = hoi("which line has the highest plan achievement?", H06, "en", mod=mod)
    out.append(("A8 H06 en highest -> ARMD 99.41%% (%s)" % t, bool(t) and chi_mot(t, "ARMD", MA_H06)
                and "99.41%" in t))
    t = hoi("line nào có sản lượng cao nhất?", H05, mod=mod)
    out.append(("A9 H05 san luong cao nhat -> RA01 11.684 (%s)" % t, bool(t) and chi_mot(t, "RA01", MA_H05)
                and "11.684" in t))
    t = hoi("line nào sản lượng thấp nhất?", H06, mod=mod)
    out.append(("A10 H06 san luong thap nhat -> ARMA 5.433 (%s)" % t, bool(t) and chi_mot(t, "ARMA", MA_H06)
                and "5.433" in t))
    return out


def phan_a():
    for ten, ok in _kiem_a():
        check(ten, ok)
    # Bo cot % san (plan_attainment_percent) khong anh huong: so tinh lai tu tu / mau
    rows = [dict(r, plan_attainment_percent=1.0) for r in H05]
    t = hoi("line nào thấp nhất so với kế hoạch?", rows)
    check("A11 cot %% san sai khong lam lech: van CA01 82,24%% (%s)" % t, bool(t) and "CA01" in t and "82,24%" in t)


# ============================================================================ B. bang nhau hang 1
def phan_b():
    rows = [{"lineCode": "L1", "plan_qty": 1200, "actual_production_qty": 1000},
            {"lineCode": "L2", "plan_qty": 6000, "actual_production_qty": 5000},
            {"lineCode": "L3", "plan_qty": 100, "actual_production_qty": 99}]
    t = hoi("line nào đạt kế hoạch thấp nhất?", rows)
    check("B1 hoa 83,33%% -> neu ca L1 va L2, khong L3 (%s)" % t,
          bool(t) and "L1" in t and "L2" in t and "L3" not in t and t.startswith("Có 2 line"))
    # Khac nhau o chu so thu 3 nhung bang nhau sau lam tron 2 chu so -> van la hoa
    rows = [{"lineCode": "X1", "plan_qty": 100000, "actual_production_qty": 82244},
            {"lineCode": "X2", "plan_qty": 100000, "actual_production_qty": 82236},
            {"lineCode": "X3", "plan_qty": 100000, "actual_production_qty": 90000}]
    t = hoi("which line has the lowest plan achievement?", rows, "en")
    check("B2 82,244 ~ 82,236 -> 2 lines tie (%s)" % t,
          bool(t) and "X1" in t and "X2" in t and "X3" not in t and t.startswith("2 lines tie"))
    rows = [{"lineCode": "Y1", "plan_qty": 100000, "actual_production_qty": 82246},
            {"lineCode": "Y2", "plan_qty": 100000, "actual_production_qty": 82244}]
    t = hoi("line nào đạt kế hoạch thấp nhất?", rows)
    check("B3 82,25 vs 82,24 -> chi Y2 (%s)" % t, bool(t) and "Y2" in t and "Y1" not in t)


# ============================================================================ C. ca bien
def phan_c():
    # Tron ten cot giua cac dong
    rows = [{"lineCode": "A", "planQty": 100, "actualQty": 90},
            {"lineCode": "B", "plan_qty": 100, "actual_production_qty": 80},
            {"lineCode": "C", "totalPlanQty": 100, "totalActualQty": 95}]
    t = hoi("line nào đạt kế hoạch thấp nhất?", rows)
    check("C1 tron ten cot -> B 80%% (%s)" % t, bool(t) and "B:" in t and "80,00%" in t and "A:" not in t)
    t = hoi("line nào đạt kế hoạch cao nhất?", rows)
    check("C2 tron ten cot cao nhat -> C 95%% (%s)" % t, bool(t) and "C:" in t and "95,00%" in t)
    # Mot dong co ca ten cu lan ten moi: ten cu thang (giu hanh vi cu cho bang tho)
    rows = [{"lineCode": "A", "planQty": 100, "plan_qty": 50, "actualQty": 40, "actual_production_qty": 49},
            {"lineCode": "B", "planQty": 100, "actualQty": 60}]
    t = hoi("line nào đạt kế hoạch thấp nhất?", rows)
    check("C3 co ca hai ten -> doc ten cu: A 40%% (%s)" % t, bool(t) and "A:" in t and "40,00%" in t)
    # Ten cu None -> doc ten moi
    rows = [{"lineCode": "A", "planQty": None, "plan_qty": 200, "actualQty": None, "actual_production_qty": 50},
            {"lineCode": "B", "plan_qty": 100, "actual_production_qty": 60}]
    t = hoi("line nào đạt kế hoạch thấp nhất?", rows)
    check("C4 ten cu None -> doc plan_qty: A 25%% (%s)" % t, bool(t) and "A:" in t and "25,00%" in t)
    # plan_qty = 0 -> bo line + ghi chu
    rows = copy.deepcopy(H05) + [{"lineCode": "ZZ01", "plan_qty": 0, "actual_production_qty": 10}]
    t = hoi("line nào đạt kế hoạch thấp nhất?", rows)
    check("C5 plan_qty 0 -> bo ZZ01, van CA01, co ghi chu bo 1 dong (%s)" % t,
          bool(t) and "CA01" in t and "ZZ01" not in t and "Bỏ qua 1 dòng" in t and "kế hoạch ≤ 0" in t)
    t = hoi("line nào đạt kế hoạch cao nhất?", rows)
    check("C6 plan_qty 0 khong thanh vo cuc -> SA01 (%s)" % t, bool(t) and "SA01" in t and "ZZ01" not in t)
    # Line x thang: cong tu, cong mau theo line roi moi chia (khong lay trung binh ty le)
    rows = [{"month": "2026-07", "lineCode": "A", "plan_qty": 1000, "actual_production_qty": 900},
            {"month": "2026-08", "lineCode": "A", "plan_qty": 100, "actual_production_qty": 10},
            {"month": "2026-07", "lineCode": "B", "plan_qty": 100, "actual_production_qty": 80},
            {"month": "2026-08", "lineCode": "B", "plan_qty": 100, "actual_production_qty": 80}]
    t = hoi("line nào đạt kế hoạch thấp nhất?", rows)
    check("C7 line x thang -> B 80%% (trung binh ty le se ra A 50%%) (%s)" % t,
          bool(t) and "B:" in t and "80,00%" in t and "A:" not in t)
    t = hoi("line nào đạt kế hoạch cao nhất?", rows)
    check("C8 line x thang cao nhat -> A 910/1.100 = 82,73%% (%s)" % t,
          bool(t) and "A:" in t and "910" in t and "1.100" in t and "82,73%" in t)
    # So khong hop le trong cot moi: NaN / inf / "1.234" mo ho -> bo dong; "1,234" doc duoc; thuc te am -> bo
    rows = [{"lineCode": "A", "plan_qty": float("nan"), "actual_production_qty": 1},
            {"lineCode": "B", "plan_qty": "inf", "actual_production_qty": 1},
            {"lineCode": "C", "plan_qty": "1.234", "actual_production_qty": 1},
            {"lineCode": "D", "plan_qty": "1,000", "actual_production_qty": 500},
            {"lineCode": "E", "plan_qty": 1000, "actual_production_qty": -5},
            {"lineCode": "F", "plan_qty": 1000, "actual_production_qty": 900}]
    t = hoi("line nào đạt kế hoạch thấp nhất?", rows)
    check("C9 so la -> D 50%%, bo 4 dong (%s)" % t,
          bool(t) and "D:" in t and "50,00%" in t and "Bỏ qua 4 dòng" in t
          and not any(("%s:" % k) in t for k in "ABCEF"))
    # "giam" tren bang computed theo thang: actual_production_qty gio cung doc duoc
    rows = []
    for m, a7, a8 in (("CA01", 15893, 10160), ("BA00", 27534, 6776), ("SA01", 19042, 10636)):
        rows.append({"month": "2026-07", "lineCode": m, "plan_qty": a7, "actual_production_qty": a7})
        rows.append({"month": "2026-08", "lineCode": m, "plan_qty": a8, "actual_production_qty": a8})
    t = hoi("line nào giảm nhiều nhất?", rows, ky=("2026-07-01", "2026-08-31"))
    check("C10 giam tren computed -> BA00 giam 20.758 (%s)" % t,
          bool(t) and "BA00" in t and "20.758" in t and "CA01" not in t)
    # Bang chi co cot ke hoach moi ma khong co thuc te -> None (khong tu bia 0)
    t = hoi("line nào đạt kế hoạch thấp nhất?", [{"lineCode": "A", "plan_qty": 10}])
    check("C11 thieu cot thuc te -> None (%s)" % t, t is None)


# ============================================================================ D. giu hanh vi cu
def phan_d():
    # D1: the production frame must yield no spec for these questions (E574).
    # CAN-S2 rows: the frame still yields a spec (top-N ignored; negation ignored).
    for cau, chi_so, chieu, nv, can_s2 in (
            ("top 3 line đạt kế hoạch thấp nhất", ["plan_attainment_percent"], "tang", "thấp nhất", True),
            ("line nào oee thấp nhất?", ["oee"], "tang", "thấp nhất", False),
            ("line nào lỗi cao nhất?", ["defect_count"], "giam", "cao nhất", False),
            ("line nào yield thấp nhất?", ["yield"], "tang", "thấp nhất", False),
            ("which line has the highest yield?", ["yield"], "giam", "highest", False),
            ("line nào có tỷ lệ lỗi thấp nhất?", ["defect_percent"], "tang", "thấp nhất", False),
            ("line nào chưa đạt kế hoạch nhiều nhất?", ["plan_attainment_percent"], "giam", "nhiều nhất", True),
            ("which line missed the plan the most?", ["plan_attainment_percent"], "giam", "most", True),
            ("which line has the lowest oee?", ["oee"], "tang", "lowest", False)):
        check("D1 spec None%s: %s" % (" CAN-S2" if can_s2 else "", cau),
              _spec(crt, cau, chi_so, chieu, nv, **_D1_THEM.get(cau, {})) is None)
    # BAI56 vong 2: moi cau o khung_tra_loi (vi/en/ko); locale la -> en (C24L). Khong con None theo locale.
    for loc in ("ko", "ko-KR", "ja"):
        t = hoi("line nào đạt kế hoạch thấp nhất?", H05, loc) or ""
        check("D2 locale %s -> cau dung ngon ngu (%s)" % (loc, t),
              (any("\uac00" <= c <= "\ud7a3" for c in t)) == loc.startswith("ko") and "82.24%" in t)
    rows = [{"lineCode": r["lineCode"], "plan_attainment_percent": r["plan_attainment_percent"]} for r in H05]
    t = hoi("line nào đạt kế hoạch thấp nhất?", rows)
    check("D3 chi co cot %% san (khong tu / mau) -> None (%s)" % t, t is None)
    t = hoi("line nào có sản lượng cao nhất?", rows)
    check("D4 san luong ma khong co cot thuc te -> None (%s)" % t, t is None)


# ============================================================================ E. qua /analyze
class FakeCache:
    def __init__(self):
        self.store, self.ttl = {}, {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl=3600):
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False))
        self.ttl[key] = ttl

    async def delete(self, key):
        self.store.pop(key, None)


async def fake_request(method, url, **kw):
    # planner.execute da bi thay -> khong luot MES nao duoc toi day
    MES_GOI.append(str(url))
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


class Ctx:
    saved = {}

    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return dict(Ctx.saved)

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


class Groq:
    plan = None

    @staticmethod
    async def chat_async(payload, timeout):
        if fs.is_selector_call(payload) and Groq.plan is not None:
            return {"choices": [{"message": {"content": json.dumps(Groq.plan)}}]}
        raise RuntimeError("b53b5: khong goi LLM ngoai chon cong cu")


class Planner:
    rows = H05
    decision = DECISION_H05

    @staticmethod
    async def execute(request):
        return {"data": copy.deepcopy(Planner.rows), "count": len(Planner.rows),
                "_execution_plan": copy.deepcopy(Planner.decision), "_semantic_plan": None}


async def fake_intent(query):
    return {"intent": "statistic", "source": "b53b5"}


async def fake_none(*a, **kw):
    return None


LLM_GOI = []
MES_GOI = []


async def fake_analysis(**kw):
    LLM_GOI.append("analysis")
    return "nhan xet gia CA01 MO01 RA01 SA01 BA00"


async def fake_about(*a, **kw):
    LLM_GOI.append("about")
    return "tra loi bang cu gia"


def fake_route(messages, *a, **kw):
    return "TRA LOI GIA"


GFC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse,
        "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
        "analysis": synthesis.generate_analysis, "about": synthesis.answer_about_result,
        "request": mes_gateway.request, "planner": appmod.planner}


def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    appmod.context_manager = Ctx()
    history.record_exchange = fake_none
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    synthesis.answer_about_result = fake_about
    mes_gateway.request = fake_request
    appmod.planner = Planner
    RC.get, RC.set, RC.delete = GFC.get, GFC.set, GFC.delete


def restore():
    RC.get, RC.set, RC.delete = REAL["get"], REAL["set"], REAL["delete"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    appmod.intent_parser.parse = REAL["parse"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    synthesis.generate_analysis = REAL["analysis"]
    synthesis.answer_about_result = REAL["about"]
    mes_gateway.request = REAL["request"]
    appmod.planner = REAL["planner"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def ask(client, text, plan, sid, saved=None):
    Groq.plan = plan
    for k in [k for k in GFC.store if k.startswith("toolsel:")]:
        GFC.store.pop(k, None)
    Ctx.saved = dict(saved or {})
    LLM_GOI.clear()
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": sid,
                                                                   "factoryCode": "TMS"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


# E158: phieu dung dang prod thay ke hoach legacy. Cau E1 hoi line thap nhat SO VOI KE HOACH ->
# chi_so plan_attainment_percent + sap_xep tang; cau thuong (E5) khong sap_xep; cau oee (E6) phieu oee.
_T8 = tk.named_day("tháng 8/2026", month="tháng 8", year="2026")
P_KH = tk.ticket("san_luong", metrics=["plan_attainment_percent"], tf=_T8, group_by=["line"],
                sort={"chieu": "tang", "so_luong_nguyen_van": "thấp nhất"})
P_KH_THUONG = tk.ticket("san_luong", metrics=["actual_production_qty", "plan_qty"], tf=_T8, group_by=["line"])
P_OEE_THAP = tk.ticket("oee", metrics=["oee"], tf=_T8, group_by=["line"],
                      sort={"chieu": "tang", "so_luong_nguyen_van": "thấp nhất"})
P_ABOUT_CAO = tk.render_result(metrics=["plan_attainment_percent"], sort={"chieu": "giam", "so_luong_nguyen_van": "cao nhất"})
P_ABOUT_THAP = tk.render_result(metrics=["plan_attainment_percent"], sort={"chieu": "tang", "so_luong_nguyen_van": "thấp nhất"})
SAVED_H05 = {"factory_code": "TMS", "last_time_from": "2026-08-01", "last_time_to": "2026-08-31",
             "last_entity": "production"}


def _kiem_e(client, tien_to="b53b5-e"):
    """[(ten, dat?)] — dung chung cho phan E va dot bien F."""
    out = []
    Planner.rows, Planner.decision = H05, DECISION_H05
    sid = tien_to + "1"
    code, body = ask(client, "line nào thấp nhất so với kế hoạch tháng 8/2026?", P_KH, sid)
    txt = str(body.get("chat_text") or "")
    out.append(("E1 /analyze computed -> 200, bang 5 dong (%s, %d)" % (
        code, len((body.get("planner_result") or {}).get("data") or [])),
        code == 200 and len((body.get("planner_result") or {}).get("data") or []) == 5))
    out.append(("E1 chat_text tat dinh CA01 82,24%% (%s)" % txt[:240],
                "82,24%" in txt and chi_mot(txt, "CA01", MA_H05)))
    out.append(("E1 0 luot LLM nhan xet (%s)" % LLM_GOI, LLM_GOI == []))
    out.append(("E1 co bang cat = False (%s)" % GFC.store.get("session:%s:last_result_cat" % sid),
                GFC.store.get("session:%s:last_result_cat" % sid) is False))
    # Luot 2 tren chinh bang vua luu (nhanh about_result, app.py ~1636)
    code, body = ask(client, "line nào đạt kế hoạch cao nhất?", P_ABOUT_CAO, sid, saved=SAVED_H05)
    txt = str(body.get("chat_text") or "")
    out.append(("E2 bang cu -> SA01 100,00%% tat dinh, khong LLM (%s | %s)" % (txt[:200], LLM_GOI),
                code == 200 and chi_mot(txt, "SA01", MA_H05) and "100,00%" in txt and LLM_GOI == []))
    # Bang cu H06 dat thang vao cache (khong qua luot 1)
    sid = tien_to + "3"
    GFC.store["session:%s:last_result" % sid] = copy.deepcopy(H06)
    GFC.store["session:%s:last_result_cat" % sid] = False
    code, body = ask(client, "line nào đạt kế hoạch thấp nhất?", P_ABOUT_THAP, sid,
                     saved={"factory_code": "DJVN", "last_time_from": "2026-07-01", "last_time_to": "2026-07-31",
                            "last_entity": "production"})
    txt = str(body.get("chat_text") or "")
    out.append(("E3 bang cu H06 -> PR01 28,42%% (%s | %s)" % (txt[:200], LLM_GOI),
                code == 200 and chi_mot(txt, "PR01", MA_H06) and "28,42%" in txt and LLM_GOI == []))
    return out


def phan_e():
    client = TestClient(appmod.app, raise_server_exceptions=False)
    MES_GOI.clear()
    for ten, ok in _kiem_e(client):
        check(ten, ok)
    # Ke hoach co limit <= so dong (bang cat) -> _bi_cat True -> giu duong LLM, khong top-1 tren phan con lai
    Planner.rows, Planner.decision = H05, dict(DECISION_H05, limit=5)
    sid = "b53b5-e4"
    code, body = ask(client, "line nào thấp nhất so với kế hoạch tháng 8/2026?", P_KH, sid)
    check("E4 limit 5 -> LLM nhan xet (%s)" % LLM_GOI, code == 200 and "analysis" in LLM_GOI)
    check("E4 co bang cat = True", GFC.store.get("session:%s:last_result_cat" % sid) is True)
    # Cau thuong tren bang computed -> van LLM nhan xet
    Planner.rows, Planner.decision = H05, DECISION_H05
    code, body = ask(client, "kế hoạch và sản lượng tháng 8/2026 theo line", P_KH_THUONG, "b53b5-e5")
    check("E5 cau thuong -> van LLM nhan xet (%s)" % LLM_GOI, code == 200 and "analysis" in LLM_GOI)
    # Cau D (oee thap nhat) tren bang computed -> van LLM
    code, body = ask(client, "line nào oee thấp nhất tháng 8/2026?", P_OEE_THAP, "b53b5-e6")
    check("E6 oee thap nhat -> van LLM (%s)" % LLM_GOI, code == 200 and "analysis" in LLM_GOI)
    check("E7 khong luot MES nao (%s)" % MES_GOI[:3], MES_GOI == [])


# ============================================================================ F. dot bien trong mkdtemp
def _nap_dot_bien(thu_muc, ten, sua):
    goc = open(crt.__file__, encoding="utf-8").read()
    moi = sua(goc)
    if moi == goc:
        return None
    duong = os.path.join(thu_muc, ten + ".py")
    with open(duong, "w", encoding="utf-8") as f:
        f.write(moi)
    spec = importlib.util.spec_from_file_location("b53b5_" + ten, duong)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _so_do(ds):
    return sum(1 for _, ok in ds if not ok)


def phan_f():
    t = tempfile.mkdtemp(prefix="b53b5_")
    try:
        check("F0 ban goc: A 0 do", _so_do(_kiem_a()) == 0)
        bo_kh = _nap_dot_bien(t, "bo_plan_qty", lambda s: s.replace(
            '_COT_KH = ("totalPlanQty", "planQty", "plan_qty")', '_COT_KH = ("totalPlanQty", "planQty")'))
        check("F1 nap duoc dot bien bo plan_qty", bo_kh is not None)
        if bo_kh is not None:
            n = _so_do(_kiem_a(bo_kh))
            check("F1 bo plan_qty -> A do (%d)" % n, n >= 8)
            # Thay module that bang ban dot bien cho /analyze (app.py: from app.ai import chi_ra_top)
            that = sys.modules["app.ai.chi_ra_top"]
            sys.modules["app.ai.chi_ra_top"] = bo_kh
            ai_pkg.chi_ra_top = bo_kh
            try:
                client = TestClient(appmod.app, raise_server_exceptions=False)
                n = _so_do(_kiem_e(client, "b53b5-f"))
            finally:
                sys.modules["app.ai.chi_ra_top"] = that
                ai_pkg.chi_ra_top = that
            check("F2 bo plan_qty -> E do (%d)" % n, n >= 3)
        dao = _nap_dot_bien(t, "dao_chon", lambda s: s.replace(
            'dinh = min(lam.values()) if order == "asc" else max(lam.values())',
            'dinh = max(lam.values()) if order == "asc" else min(lam.values())'))
        check("F3 nap duoc dot bien dao min/max", dao is not None)
        if dao is not None:
            n = _so_do(_kiem_a(dao))
            check("F3 dao min/max -> A do (%d)" % n, n >= 8)
        # Sau dot bien, ban that van dung
        check("F4 ban goc sau dot bien: A 0 do", _so_do(_kiem_a()) == 0 and sys.modules["app.ai.chi_ra_top"] is crt)
    finally:
        shutil.rmtree(t, ignore_errors=True)


try:
    logging.getLogger().setLevel(logging.WARNING)
    phan_a()
    phan_b()
    phan_c()
    phan_d()
    install()
    phan_e()
    phan_f()
finally:
    restore()

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
