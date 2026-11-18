# -*- coding: utf-8 -*-
"""B53e1 + B53e5 — "X nao ... nhat" tren bang dung may / loi / OEE tra loi tat dinh; bo cham bo dong "ℹ️".

Truoc B53e1 chi bang san xuat (B53b2/B53b5) co duong tat dinh; H04.2/H10.2/H14.2 (may dung lau nhat), H11.2 (line
loi nhieu nhat), H12.2 (line OEE thap nhat) di LLM -> dung top nhung viet them "may tiep theo / khuyen nghi MO01".

A. nhan_dien_chi_so: vi co dau / khong dau / en, "nhat" dau / giua / cuoi cau, ca ba entity; cau khong phai
   xep hang ("moi nhat", "it nhat 3 ngay", "at least"), chieu mo ho, gioi han them (trieu chung, ma line / may,
   ca, tai sao, phu dinh, "nha may nao"), entity khac -> None; nhan_dien cu khong doi.
B. tra_loi_chi_so tren rows THAT (eval_20261010 H04.2, H10.2-dang may x thang, H14.2 DJVN, H11.2, H12.2): dung top,
   khong nhac doi tuong khac, so tu rows; en.
C. Ca bien: rows rong, 1 dong, hoa, NaN / None / inf / rac, so am, chuoi so ("1,234"), Decimal, hai nha may tron,
   OEE nhieu dong mot line -> None, bang theo may hoi "line nao" -> None, thieu cot -> None.
D. Qua /analyze (planner / Groq / Redis gia): duong synthesis -> 0 luot LLM, giu dong "ℹ️ Số vô lý"; bang cat
   (limit) -> LLM; cau thuong -> LLM; hoi tren bang cu entity oee -> tat dinh.
E. Bo cham (run_eval): dong "ℹ️" khong tinh vao liet ke them (H06.3), nhung van tinh "co chi ra"; liet ke that
   ngoai dong ℹ️ van SAI. expected.defect_by_line / oee_by_line tren snapshot gia (mkdtemp) va snapshot that (neu co).
F. Dot bien chep chi_ra_top.py vao tempfile.mkdtemp(): dao min/max -> B do; bo danh sach tu cho phep -> A do.
   E312: nhan_dien / nhan_dien_chi_so da xoa — A/B chay duong khung song kiem_khung + nhan_dien_tu_phieu;
   F2 retire (code cho_phep/_TU_KY da xoa); ca CAN-S2 giu nguyen ky vong, GS duyet tung ca.

Chay:  python tests/test_b53e1_chi_so_nhat.py   (tu thu muc Backend). Khong goi Groq / MES / Redis / DB that.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import copy
import decimal
import gzip
import importlib.util
import io
import json
import logging
import os
import shutil
import sys
import tempfile

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
EVAL_DIR = os.path.join(BACKEND, "tests", "eval")
sys.path.insert(0, BACKEND)
sys.path.insert(0, EVAL_DIR)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b53e1"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB53e1-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b53e1:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from fastapi.testclient import TestClient  # noqa: E402

import expected as exp  # noqa: E402
import run_eval  # noqa: E402
from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import data_notes, mes_gateway  # noqa: E402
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


# Superlative words the frame keeps (nguyen_van must be a substring of the question).
_SIEU = ("nhiều lần nhất", "nhieu lan nhat", "nhiều lỗi nhất", "nhieu loi nhat",
         "nhiều nhất", "nhieu nhat", "lâu nhất", "lau nhat",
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
    ("máy nào mới nhất?", "loss_time"), ("máy nào dừng ít nhất 3 ngày?", "loss_time"),
    ("which machine stopped at least 3 times?", "loss_time"), ("máy nào dừng tối đa 2 giờ", "loss_time"),
    ("line nào lỗi tốt nhất", "defect"), ("máy nào dừng kém nhất", "loss_time"),
    ("line nào OEE cao nhất và thấp nhất?", "oee"), ("máy nào dừng lâu nhất bao nhiêu phút?", "loss_time"),
    ("máy TMS-024-0001 có dừng lâu nhất không", "loss_time"), ("tại sao máy nào dừng lâu nhất", "loss_time"),
    ("line nào hiệu suất thấp nhất", "oee"), ("", "loss_time"), (None, "oee"),
}
# (cau, entity) -> (chi_so, chieu, nguyen_van, group_by) for want-None rows that
# still carry a ranking frame on the live path (rule-based None, or CAN-S2).
_KHUNG_NONE = {
    ("máy nào dừng ít nhất?", "loss_time"): (["loss_minutes"], "tang", "ít nhất", None),
    ("line nào ít lỗi nhất?", "defect"): (["defect_count"], "tang", "ít nhất", None),
    ("nhà máy nào dừng nhiều nhất", "loss_time"): (["loss_minutes"], "giam", "nhiều nhất", ["factory"]),
    ("line nào tỷ lệ lỗi cao nhất", "defect"): (["defect_percent"], "giam", "cao nhất", None),
    ("line nào OA thấp nhất", "oee"): (["oa_pct"], "tang", "thấp nhất", None),
    ("máy nào dừng lâu nhất?", "production"): (["loss_minutes"], "giam", "lâu nhất", None),
    ("máy nào dừng lâu nhất?", None): (["loss_minutes"], "giam", "lâu nhất", None),
    ("máy nào dừng lâu nhất?", "inventory"): (["loss_minutes"], "giam", "lâu nhất", None),
    # CAN-S2: the frame yields a spec the old parser refused (limit ignored).
    ("line nào lỗi trầy dây nhiều nhất?", "defect"): (["defect_count"], "giam", "nhiều nhất", None),
    ("máy nào dừng vì hỏng khuôn lâu nhất", "loss_time"): (["loss_minutes"], "giam", "lâu nhất", ["equipment"]),
    ("máy nào của line CA01 dừng lâu nhất", "loss_time"): (["loss_minutes"], "giam", "lâu nhất", ["equipment"]),
    ("line nào OEE ca đêm thấp nhất", "oee"): (["oee"], "tang", "thấp nhất", None),
    ("line nào không bị lỗi nhiều nhất", "defect"): (["defect_count"], "giam", "nhiều nhất", None),
    ("top 3 máy dừng lâu nhất", "loss_time"): (["loss_minutes"], "giam", "lâu nhất", ["equipment"]),
    ("những máy nào dừng lâu nhất", "loss_time"): (["loss_minutes"], "giam", "lâu nhất", ["equipment"]),
    ("máy nào dừng lâu nhất, nhiều lần nhất", "loss_time"): (["loss_minutes", "loss_count"], "giam", "lâu nhất", ["equipment"]),
    ("máy nào dừng nhiều nhất 5 lần", "loss_time"): (["loss_count"], "giam", "nhiều nhất", None),
}
# A rows whose old expectation cannot be met on the live path (kept as live checks).
_CAN_S2_A = {
    ("máy nào dừng nhiều lần nhất T8?", "loss_time"),
    ("Which machine stopped the most times in July 2026?", "loss_time"),
    ("line nào lỗi trầy dây nhiều nhất?", "defect"),
    ("máy nào dừng vì hỏng khuôn lâu nhất", "loss_time"),
    ("máy nào của line CA01 dừng lâu nhất", "loss_time"),
    ("line nào OEE ca đêm thấp nhất", "oee"), ("line nào không bị lỗi nhiều nhất", "defect"),
    ("top 3 máy dừng lâu nhất", "loss_time"), ("những máy nào dừng lâu nhất", "loss_time"),
    ("máy nào dừng lâu nhất, nhiều lần nhất", "loss_time"),
}
_CHI_TU_METRIC = {"loss_minutes": "loss_minutes", "loss_count": "loss_count",
                  "defect_count": "defect_count", "oee_pct": "oee"}
# E312: extra ticket fields per CAN-S2 row (the live frame for that question).
# Symptom / cause have no ontology pham_vi key, so the frame carries the span
# as chua_hieu loai pham_vi (unmapped scope span); a stated count span such as
# "5 lan" is sap_xep.so_luong_nguyen_van, not a pure top-1.
_KHUNG_THEM = {
    ("line nào lỗi trầy dây nhiều nhất?", "defect"): {
        "chua_hieu": [{"nguyen_van": "trầy dây", "loai": "pham_vi"}]},
    ("máy nào dừng vì hỏng khuôn lâu nhất", "loss_time"): {
        "chua_hieu": [{"nguyen_van": "hỏng khuôn", "loai": "pham_vi"}]},
    ("máy nào của line CA01 dừng lâu nhất", "loss_time"): {
        "doi_tuong": [{"nguyen_van": "CA01", "loai": "line"}]},
    ("line nào OEE ca đêm thấp nhất", "oee"): {
        "pham_vi": {"ca": {"gia_tri": "ca_dem", "nguyen_van": "ca đêm"}}},
    ("line nào không bị lỗi nhiều nhất", "defect"): {"phu_dinh": True},
    ("top 3 máy dừng lâu nhất", "loss_time"): {"so_luong": "top 3"},
    ("những máy nào dừng lâu nhất", "loss_time"): {"so_luong": "những"},
    ("máy nào dừng nhiều nhất 5 lần", "loss_time"): {"so_luong": "5 lần"},
}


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
    m = mod or crt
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


# ============================================================================ du lieu that (eval 10/10, B53d)
# H04.2 (TMS T8, "máy nào dừng nhiều nhất?", loss.machine): 25 dong, chep cot dung o day.
_H04 = [("TMS-024-0001", "CAS01-010", "CA01", 5, 1119.5), ("TMS-022-0001", "CAS01-010", "CA01", 5, 894.0),
        ("TMS-023-0001", "CAS01-010", "CA01", 4, 874.0),
        ("TMS-002-0001", "40.5 - Magnetization and flux measurement", "MO01", 11, 820.0),
        ("TMS-036-0001", "MOT01-040", "RA01", 10, 727.8), ("TMS-017-0001", "MOT01-010", "RA01", 9, 701.9),
        ("TMS-019-0001", "MOT01-030", "RA01", 11, 692.5), ("TMS-018-0001", "MOT01-020", "RA01", 9, 642.1),
        ("TMS-042-0001", "CAS01-120", "CA01", 2, 548.3), ("TMS-010-0001", "CAS01-050", "CA01", 1, 514.2),
        ("TMS-025-0001", "CAS01-030", "CA01", 4, 453.4), ("TMS-034-0001", "MOT01-090", "MO01", 8, 447.6),
        ("TMS-026-0001", "CAS01-020", "CA01", 6, 432.9), ("TMS-009-0001", "MOT01-070", "MO01", 7, 405.0),
        ("TMS-006-0001", "CAS01-040", "CA01", 4, 364.3), ("TMS-007-0001", "CAS01-060", "CA01", 2, 331.1),
        ("TMS-031-0001", "STA01-020", "SA01", 1, 299.9), ("TMS-021-0001", "STA01-040", "SA01", 6, 282.1),
        ("TMS-020-0001", "STA01-040", "SA01", 6, 278.1), ("TMS-030-0001", "CAS01-110", "CA01", 4, 230.0),
        ("TMS-008-0001", "CAS01-100", "CA01", 3, 223.9), ("TMS-035-0001", "MOT01-110", "MO01", 3, 211.0),
        ("TMS-029-0001", "CAS01-110", "CA01", 3, 183.9), ("TMS-016-0001", "ROT01-020", "RA01", 2, 175.2),
        ("TMS-027-0001", "CAS01-070", "CA01", 1, 48.4)]
H04 = [{"equipment": e, "equipment_name": n, "lineCode": ln, "loss_count": c, "loss_minutes": m,
        "factoryCode": "TMS"} for e, n, ln, c, m in _H04]
MA_H04 = [r["equipment"] for r in H04]
# H10.2 dang may x thang (T7 + T8): TMS-022-0001 T7 947,1 + T8 894,0 = 1.841,2 (tren may cua H04 T8 1.119,5)
H10 = copy.deepcopy(H04) + [
    {"equipment": "TMS-022-0001", "equipment_name": "CAS01-010", "lineCode": "CA01", "loss_count": 7,
     "loss_minutes": 947.2, "factoryCode": "TMS", "month": "2026-07"},
    {"equipment": "TMS-024-0001", "equipment_name": "CAS01-010", "lineCode": "CA01", "loss_count": 2,
     "loss_minutes": 100.0, "factoryCode": "TMS", "month": "2026-07"}]
# H14.2 (DJVN T7, "máy nào dừng lâu nhất?"): 3 dong nguyen ban
H14 = [{"equipment": "0605GB03-085-0001", "equipment_name": "Balance 085B - B", "lineCode": "ARMB", "process": "1457",
        "loss_count": 9, "loss_minutes": 1901.7, "work_minutes": 55845.0, "availability_pct": 96.59,
        "factoryCode": "DJVN"},
       {"equipment": "0404FS02-079-0001", "equipment_name": "Fusing B", "lineCode": "ARMB", "process": "1411",
        "loss_count": 16, "loss_minutes": 1133.1, "work_minutes": 59805.0, "availability_pct": 98.11,
        "factoryCode": "DJVN"},
       {"equipment": "1002GB03-056-0001", "equipment_name": "ARM insert F.cover B", "lineCode": "ASSB",
        "process": "1570", "loss_count": 3, "loss_minutes": 259.3, "work_minutes": 18255.0,
        "availability_pct": 98.58, "factoryCode": "DJVN"}]
MA_H14 = [r["equipment"] for r in H14]
# H11.2 (TMS T8, "line nào bị lỗi nhiều nhất?", kpi.defect.symptom.line): 18 dong line x trieu chung
_H11 = [("CA01", "IL00003", 1.0), ("CA01", "IN00004", 1.0), ("CA01", "IP00002", 11.0), ("CA01", "IP00004", 1.0),
        ("MO01", "AE00006", 9.0), ("MO01", "AF00001", 1.0), ("MO01", "AH00004", 19.0), ("MO01", "MB00002", 1.0),
        ("MO01", "MC00004", 2.0), ("MO01", "ME00006", 1.0), ("MO01", "MG00006", 1.0), ("MO01", "MH00013", 279.0),
        ("RA01", "AD00013", 31.0), ("SA01", "EC00007", 17.0), ("SA01", "EC00008", 1.0), ("SA01", "EC00009", 1.0),
        ("SA01", "ED00002", 2.0), ("SA01", "ED00010", 2.0)]
H11 = [{"lineCode": ln, "symptom": s, "defect_count": c, "factoryCode": "TMS"} for ln, s, c in _H11]
# H12.2 (TMS T8, "line nào thấp nhất?", oee.line): 5 dong; BA00 OP/OEE 460,96 % (so vo ly, giu nguyen)
_H12 = [("BA00", 100.0, 460.96, 100.0, 460.96), ("CA01", 86.25, 86.78, 99.85, 74.74),
        ("MO01", 96.58, 81.4, 97.13, 76.35), ("RA01", 88.52, 96.5, 99.74, 85.2), ("SA01", 99.62, 90.98, 99.78, 90.44)]
H12 = [{"lineCode": ln, "oa_pct": a, "op_pct": p, "oq_pct": q, "oee_pct": o, "factoryCode": "TMS"}
       for ln, a, p, q, o in _H12]
LINES_TMS = ["BA00", "CA01", "MO01", "RA01", "SA01"]


def chi_mot(text, top, ma):
    t = str(text or "")
    return top in t and not any(k in t for k in ma if k != top)


def hoi(cau, entity, rows, loc="vi", mod=None):
    m = mod or crt
    return m.tra_loi_chi_so(_spec_nhan(cau, entity, None, mod), copy.deepcopy(rows), loc)


# ============================================================================ A. nhan dien
NHAN = [
    # (cau, entity, (kind, order, metric) | None)
    ("máy nào dừng nhiều nhất?", "loss_time", ("equipment", "desc", "loss_minutes")),
    ("may nao dung nhieu nhat?", "loss_time", ("equipment", "desc", "loss_minutes")),
    ("máy nào nhiều nhất?", "loss_time", ("equipment", "desc", "loss_minutes")),
    ("máy nào dừng lâu nhất?", "loss_time", ("equipment", "desc", "loss_minutes")),
    ("Dừng lâu nhất là máy nào?", "loss_time", ("equipment", "desc", "loss_minutes")),
    ("Lâu nhất là máy nào vậy", "loss_time", ("equipment", "desc", "loss_minutes")),
    ("thiết bị nào dừng máy nhiều nhất tháng 8/2026", "loss_time", ("equipment", "desc", "loss_minutes")),
    ("máy nào dừng nhiều lần nhất T8?", "loss_time", ("equipment", "desc", "loss_count")),
    ("which machine has the most downtime?", "loss_time", ("equipment", "desc", "loss_minutes")),
    ("Which machine stopped the most times in July 2026?", "loss_time", ("equipment", "desc", "loss_count")),
    ("which equipment had the longest stoppage?", "loss_time", ("equipment", "desc", "loss_minutes")),
    ("máy nào dừng lâu nhất ở nhà máy DJVN tháng 7", "loss_time", ("equipment", "desc", "loss_minutes")),
    ("line nào dừng lâu nhất?", "loss_time", ("line", "desc", "loss_minutes")),
    ("line nào bị lỗi nhiều nhất?", "defect", ("line", "desc", "defect_count")),
    ("line nao bi loi nhieu nhat thang 8", "defect", ("line", "desc", "defect_count")),
    ("Nhiều lỗi nhất là line nào?", "defect", ("line", "desc", "defect_count")),
    ("which line has the most defects?", "defect", ("line", "desc", "defect_count")),
    ("line nào thấp nhất?", "oee", ("line", "asc", "oee_pct")),
    ("line nao oee thap nhat", "oee", ("line", "asc", "oee_pct")),
    ("Thấp nhất là line nào?", "oee", ("line", "asc", "oee_pct")),
    ("line nào có OEE cao nhất tháng 8/2026 nhà máy TMS?", "oee", ("line", "desc", "oee_pct")),
    ("line nào kém nhất", "oee", ("line", "asc", "oee_pct")),
    ("line nào tốt nhất", "oee", ("line", "desc", "oee_pct")),
    ("which line has the lowest OEE?", "oee", ("line", "asc", "oee_pct")),
    ("What line had the best OEE last month?", "oee", ("line", "desc", "oee_pct")),
    # --- khong phai xep hang / khong chac -> None
    ("máy nào mới nhất?", "loss_time", None),
    ("máy nào dừng ít nhất 3 ngày?", "loss_time", None),
    ("which machine stopped at least 3 times?", "loss_time", None),
    ("máy nào dừng nhiều nhất 5 lần", "loss_time", None),
    ("máy nào dừng tối đa 2 giờ", "loss_time", None),
    ("máy nào dừng ít nhất?", "loss_time", None),              # may khong dung vang mat khoi bang
    ("line nào ít lỗi nhất?", "defect", None),
    ("line nào lỗi tốt nhất", "defect", None),                 # kem/tot khong ro chieu voi loi
    ("máy nào dừng kém nhất", "loss_time", None),
    ("line nào OEE cao nhất và thấp nhất?", "oee", None),
    ("máy nào dừng lâu nhất, nhiều lần nhất", "loss_time", None),
    ("máy nào dừng lâu nhất bao nhiêu phút?", "loss_time", None),
    ("line nào lỗi trầy dây nhiều nhất?", "defect", None),      # gioi han trieu chung
    ("máy nào dừng vì hỏng khuôn lâu nhất", "loss_time", None),  # gioi han nguyen nhan
    ("máy nào của line CA01 dừng lâu nhất", "loss_time", None),
    ("máy TMS-024-0001 có dừng lâu nhất không", "loss_time", None),
    ("line nào OEE ca đêm thấp nhất", "oee", None),
    ("tại sao máy nào dừng lâu nhất", "loss_time", None),
    ("line nào không bị lỗi nhiều nhất", "defect", None),
    ("nhà máy nào dừng nhiều nhất", "loss_time", None),
    ("line nào tỷ lệ lỗi cao nhất", "defect", None),
    ("line nào hiệu suất thấp nhất", "oee", None),
    ("line nào OA thấp nhất", "oee", None),
    ("top 3 máy dừng lâu nhất", "loss_time", None),
    ("những máy nào dừng lâu nhất", "loss_time", None),
    ("máy nào dừng lâu nhất?", "production", None),
    ("máy nào dừng lâu nhất?", None, None),
    ("máy nào dừng lâu nhất?", "inventory", None),
    ("", "loss_time", None),
    (None, "oee", None),
    # E312 retired (harness-only rows the live path never receives: entity always
    # follows the tool chosen for the question; garbled / length-guard /
    # stray-foreign-char cases tested only the deleted parser):
    # ("line nào lỗi nhiều nhất", "oee"), ("máy nào dừng lâu nhất", "defect"),
    # ("line nào máy nào dừng lâu nhất", "loss_time"),
    # ("máy nào dừng lâu nhất " + "x" * 400, "loss_time"), ("机器 máy nào dừng lâu nhất", "loss_time").
]


def phan_a():
    for cau, ent, want in NHAN:
        got = _spec_nhan(cau, ent, want)
        g = (got["kind"], got["order"], got["metric"]) if got else None
        check("A%s %r / %s -> %s (nhan %s)" % (" CAN-S2" if (cau, ent) in _CAN_S2_A else "", cau, ent, want, g),
              g == want)
    # Cau giu dau dang NFD / NBSP / ky tu rong
    import unicodedata
    check("A NFD", _spec(crt, unicodedata.normalize("NFD", "máy nào dừng lâu nhất"),
                  ["loss_minutes"], "giam", "lâu nhất", "loss_time", ["equipment"]))
    check("A NBSP + ZWSP", _spec(crt, "máy nào dừng​ lâu nhất", ["loss_minutes"], "giam", "lâu nhất", "loss_time", ["equipment"]))
    # Duong san xuat (entity production) khong doi voi cac cau nay
    for cau, chi_so, chieu, nv in (("máy nào dừng lâu nhất?", ["loss_minutes"], "giam", "lâu nhất"),
                                   ("line nào bị lỗi nhiều nhất?", ["defect_count"], "giam", "nhiều nhất"),
                                   ("line nao oee thap nhat", ["oee"], "tang", "thap nhat")):
        check("A production van None: %s" % cau, _spec(crt, cau, chi_so, chieu, nv, "production") is None)
    check("A production van bat cau san luong",
          _spec(crt, "line nào sản lượng cao nhất", ["actual_production_qty"], "giam", "cao nhất",
                "production") is not None)


# ============================================================================ B. rows that
def _kiem_b(mod=None):
    out = []
    t = hoi("máy nào dừng nhiều nhất?", "loss_time", H04, mod=mod)
    out.append(("B H04.2 -> TMS-024-0001 1.119,5 phut (%s)" % t,
                chi_mot(t, "TMS-024-0001", MA_H04) and "1.119,5 phút" in t))
    t = hoi("máy nào nhiều nhất?", "loss_time", H10, mod=mod)
    out.append(("B H10.2 may x thang cong -> TMS-022-0001 1.841,2 (%s)" % t,
                chi_mot(t, "TMS-022-0001", MA_H04) and "1.841,2" in t))
    t = hoi("máy nào dừng lâu nhất?", "loss_time", H14, mod=mod)
    out.append(("B H14.2 DJVN -> Balance 085B 1.901,7 (%s)" % t,
                chi_mot(t, "0605GB03-085-0001", MA_H14) and "1.901,7" in t and "Balance 085B - B" in t))
    t = hoi("máy nào dừng nhiều lần nhất?", "loss_time", H14, mod=mod)
    # CAN-S2: loss_count has no frame path (kiem_khung drops it), so the spec is None.
    out.append(("B H14 so lan CAN-S2 -> Fusing B 16 lan (%s)" % t, chi_mot(t, "0404FS02-079-0001", MA_H14) and "16 lần" in t))
    t = hoi("line nào bị lỗi nhiều nhất?", "defect", H11, mod=mod)
    out.append(("B H11.2 -> MO01 313 loi (%s)" % t, chi_mot(t, "MO01", LINES_TMS) and "313 lỗi" in t))
    t = hoi("line nào thấp nhất?", "oee", H12, mod=mod)
    out.append(("B H12.2 -> CA01 74,74%% (%s)" % t, chi_mot(t, "CA01", LINES_TMS) and "74,74%" in t))
    t = hoi("line nào có OEE cao nhất?", "oee", H12, mod=mod)
    out.append(("B OEE cao nhat -> BA00 460,96%% (so vo ly bao dung so) (%s)" % t,
                chi_mot(t, "BA00", LINES_TMS) and "460,96%" in t))
    t = hoi("which machine has the most downtime?", "loss_time", H04, loc="en", mod=mod)
    out.append(("B en H04 -> 1,119.5 min (%s)" % t, chi_mot(t, "TMS-024-0001", MA_H04) and "1,119.5 min" in t
                and t.startswith("The machine")))
    t = hoi("which line has the lowest OEE?", "oee", H12, loc="en-US", mod=mod)
    out.append(("B en OEE -> CA01 74.74%% (%s)" % t, chi_mot(t, "CA01", LINES_TMS) and "74.74%" in t))
    t = hoi("which line has the most defects?", "defect", H11, loc="en", mod=mod)
    out.append(("B en loi -> MO01 313 defects (%s)" % t, "MO01: 313 defects" in t))
    return out


def phan_b():
    for ten, ok in _kiem_b():
        check(ten, ok)
    # BAI56 vong 2: moi cau o khung_tra_loi, day du vi/en/ko -> ko ra cau tieng Han (khong con None)
    _k = hoi("máy nào dừng lâu nhất", "loss_time", H04, loc="ko") or ""
    check("B locale ko -> cau tieng Han", any("\uac00" <= c <= "\ud7a3" for c in _k))
    check("B rows khong phai list -> None", crt.tra_loi_chi_so(_spec(
        crt, "máy nào dừng lâu nhất", ["loss_minutes"], "giam", "lâu nhất", "loss_time", ["equipment"]),
        {"data": H04}, "vi") is None)
    check("B spec la None -> None", crt.tra_loi_chi_so(None, H04, "vi") is None)
    check("B spec metric la -> None", crt.tra_loi_chi_so({"kind": "line", "order": "asc", "metric": "x"}, H12) is None)


# ============================================================================ C. ca bien
def phan_c():
    q_may, q_loi, q_oee = "máy nào dừng lâu nhất", "line nào bị lỗi nhiều nhất", "line nào OEE thấp nhất"
    t = hoi(q_may, "loss_time", [])
    check("C rows rong -> noi khong co du lieu (%s)" % t, t and "Không có dữ liệu" in t)
    t = hoi(q_oee, "oee", [], loc="en")
    check("C rows rong en (%s)" % t, t and "no data" in t)
    t = hoi(q_may, "loss_time", ["rac", None])
    check("C rows toan phan tu khong phai dict -> khong co du lieu (%s)" % t, t and "Không có dữ liệu" in t)
    t = hoi(q_may, "loss_time", H04[:1])
    check("C 1 dong -> chinh dong do (%s)" % t, chi_mot(t, "TMS-024-0001", MA_H04))
    hoa = [dict(H04[0]), dict(H04[1], loss_minutes=1119.5), dict(H04[2])]
    t = hoi(q_may, "loss_time", hoa)
    check("C hoa 2 may -> neu ca hai (%s)" % t,
          t and t.startswith("Có 2 máy") and "TMS-024-0001" in t and "TMS-022-0001" in t and "TMS-023-0001" not in t)
    hoa_oee = [dict(H12[1]), dict(H12[2], oee_pct=74.74), dict(H12[3])]
    t = hoi(q_oee, "oee", hoa_oee)
    check("C hoa OEE (%s)" % t, t and "Có 2 line cùng OEE thấp nhất" in t and "CA01" in t and "MO01" in t)
    t = hoi("which line has the lowest OEE?", "oee", hoa_oee, loc="en")
    check("C hoa en (%s)" % t, t and t.startswith("2 lines tie"))
    # hoa sau lam tron hien thi (74,741 va 74,744 deu hien 74,74)
    t = hoi(q_oee, "oee", [dict(H12[1], oee_pct=74.741), dict(H12[2], oee_pct=74.744)])
    check("C hoa sau lam tron 2 so -> neu ca hai (%s)" % t, t and "CA01" in t and "MO01" in t)
    nan = [dict(H04[0], loss_minutes=float("nan")), dict(H04[1]), dict(H04[2], loss_minutes=None),
           dict(H04[3], loss_minutes=float("inf")), dict(H04[4], loss_minutes="rac")]
    t = hoi(q_may, "loss_time", nan)
    check("C NaN/None/inf/rac bi loai, ghi chu 4 dong (%s)" % t,
          chi_mot(t, "TMS-022-0001", MA_H04) and "Bỏ qua 4 dòng" in t)
    t = hoi("which machine has the most downtime?", "loss_time", nan, loc="en")
    check("C ghi chu en (%s)" % t, t and "Skipped 4 rows" in t)
    t = hoi(q_may, "loss_time", [dict(H04[0], loss_minutes=None), dict(H04[1], loss_minutes=float("nan"))])
    check("C toan None/NaN -> noi khong dong nao hop le, khong bia (%s)" % t,
          t and "không dòng nào có số hợp lệ" in t and "Bỏ qua 2 dòng" in t)
    am = [dict(H04[0], loss_minutes=-5000.0), dict(H04[1])]
    t = hoi(q_may, "loss_time", am)
    check("C so am bi loai (%s)" % t, chi_mot(t, "TMS-022-0001", MA_H04) and "Bỏ qua 1 dòng" in t)
    t = hoi(q_oee, "oee", [dict(H12[1], oee_pct=-3.0), dict(H12[2])])
    check("C OEE am bi loai (%s)" % t, chi_mot(t, "MO01", LINES_TMS) and "Bỏ qua 1 dòng" in t)
    chuoi = [dict(H04[0], loss_minutes="1,119.5"), dict(H04[1], loss_minutes="2,894.0"), dict(H04[2])]
    t = hoi(q_may, "loss_time", chuoi)
    check("C chuoi so '2,894.0' doc duoc (%s)" % t, chi_mot(t, "TMS-022-0001", MA_H04) and "2.894 phút" in t)
    t = hoi(q_may, "loss_time", [dict(H04[0], loss_minutes="1.119"), dict(H04[1])])
    check("C chuoi '1.119' mo ho -> bo dong (%s)" % t, chi_mot(t, "TMS-022-0001", MA_H04) and "Bỏ qua 1 dòng" in t)
    t = hoi(q_loi, "defect", [dict(H11[0], defect_count=decimal.Decimal("400")), dict(H11[11])])
    check("C Decimal (%s)" % t, chi_mot(t, "CA01", LINES_TMS) and "400 lỗi" in t)
    t = hoi(q_may, "loss_time", [dict(H04[0], loss_minutes=True), dict(H04[1])])
    check("C bool khong phai so (%s)" % t, chi_mot(t, "TMS-022-0001", MA_H04))
    # int tho vuot float max: float() nem OverflowError -> phai bo dong, khong vo ca cau tra loi
    for big in (10 ** 309, -(10 ** 309)):
        try:
            t = hoi(q_may, "loss_time", [dict(H04[0], loss_minutes=big), dict(H04[1])])
        except Exception as e:  # noqa: BLE001
            t = "NEM %r" % e
        check("C int %s10**309 bi bo, khong crash (%s)" % ("-" if big < 0 else "", t),
              chi_mot(t, "TMS-022-0001", MA_H04) and "Bỏ qua 1 dòng" in t)
    # Hai nha may tron mot bang: ma line trung -> khoa gom ca nha may
    tron = [{"lineCode": "BA01", "defect_count": 5, "factoryCode": "TMS"},
            {"lineCode": "BA01", "defect_count": 7, "factoryCode": "DJVN"},
            {"lineCode": "CA01", "defect_count": 9, "factoryCode": "TMS"}]
    t = hoi(q_loi, "defect", tron)
    check("C hai nha may: khong cong BA01 cua hai ben (12) -> CA01 TMS (%s)" % t,
          t and "CA01" in t and "TMS" in t and "BA01" not in t and "12" not in t)
    t = hoi(q_may, "loss_time", H04[:3] + H14)
    check("C bang may TMS + DJVN -> may DJVN (%s)" % t, t and "0605GB03-085-0001" in t and "DJVN" in t)
    # OEE nhieu dong mot line (line x thang) -> ty le khong cong duoc -> None
    t = hoi(q_oee, "oee", [dict(H12[1], month="2026-07"), dict(H12[1], month="2026-08"), dict(H12[2])])
    check("C OEE line x thang -> None (LLM)", t is None)
    # Bang theo MAY ma hoi "line nao dung lau nhat" -> None (dung may khong phai dung line)
    check("C hoi line tren bang may -> None", hoi("line nào dừng lâu nhất", "loss_time", H04) is None)
    check("C hoi may tren bang line -> None", hoi(q_may, "loss_time",
                                                 [{"lineCode": "CA01", "loss_minutes": 10}]) is None)
    check("C bang thieu cot chi so -> None", hoi(q_oee, "oee", [{"lineCode": "CA01", "oa_pct": 80}]) is None)
    check("C bang khong co ma -> None", hoi(q_oee, "oee", [{"oee_pct": 80}]) is None)
    t = hoi("line nào dừng lâu nhất", "loss_time", [{"line": "CA01", "loss_minutes": 10.0},
                                                     {"line": "MO01", "loss_minutes": 30.26}])
    check("C bang dung line (cot line) -> MO01 30,3 (%s)" % t, t and "MO01" in t and "30,3 phút" in t)
    t = hoi(q_may, "loss_time", [dict(H04[0], loss_minutes=450.0)])
    check("C so nguyen khong in ,0 (%s)" % t, t and "450 phút" in t)
    t = hoi(q_may, "loss_time", [{"equipment": {"code": "EQ-1"}, "loss_minutes": 3}])
    check("C ma la dict {code} (%s)" % t, t and "EQ-1" in t)


# ============================================================================ D. qua /analyze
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


MES_GOI = []
LLM_GOI = []


async def fake_request(method, url, **kw):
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
        raise RuntimeError("b53e1: khong goi LLM ngoai chon cong cu")


SO_VO_LY = "Số vô lý: BA00 OP 460,96% > 100% — lịch làm việc MES có 1 ngày (450 phút); kiểm tra lịch làm việc."


class Planner:
    rows = H12
    decision = None
    ghi_chu = None

    @staticmethod
    async def execute(request):
        if Planner.ghi_chu:
            data_notes.mark_note(Planner.ghi_chu, "Implausible figure: BA00")
        return {"data": copy.deepcopy(Planner.rows), "count": len(Planner.rows),
                "_execution_plan": copy.deepcopy(Planner.decision), "_semantic_plan": None}


async def fake_intent(query):
    return {"intent": "statistic", "source": "b53e1"}


async def fake_none(*a, **kw):
    return None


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


def ask(client, text, plan, sid, saved=None, factory="TMS"):
    Groq.plan = plan
    for k in [k for k in GFC.store if k.startswith("toolsel:")]:
        GFC.store.pop(k, None)
    Ctx.saved = dict(saved or {})
    LLM_GOI.clear()
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": sid,
                                                                   "factoryCode": factory}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


def _dec(entity, tid, group_by, factory="TMS", frm="2026-08-01", to="2026-08-31", **kw):
    d = {"entity": entity, "action": "statistic", "filters": {"factoryCode": factory, "from": frm, "to": to},
         "group_by": group_by, "order_by": None, "limit": None, "metrics": None, "template_id": tid,
         "adapter": "oee", "viz": "table"}
    d.update(kw)
    return d


DEC_OEE = _dec("oee", "oee.line", ["line"], fixed_params={"view": "oee"})
DEC_LOSS = _dec("loss_time", "loss.machine", ["equipment"], fixed_params={"view": "loss_machine"})
DEC_LOSS_DJ = _dec("loss_time", "loss.machine", ["equipment"], factory="DJVN", frm="2026-07-01", to="2026-07-31",
                   fixed_params={"view": "loss_machine"})
DEC_LOI = _dec("defect", "kpi.defect.symptom.line", ["line", "symptom"], adapter=None, type="computed")
# E158: phieu dung dang prod thay ke hoach legacy: chi_so + sap_xep (tu chi huong nguyen van trong cau)
# + chia_theo + thoi_gian ngay_ten; cau thuong / nguong (D7, D8) khong sap_xep.
_T8 = tk.named_day("tháng 8/2026", month="tháng 8", year="2026")
_T7 = tk.named_day("tháng 7/2026", month="tháng 7", year="2026")
P_OEE = tk.ticket("oee", metrics=["oee"], tf=_T8, group_by=["line"],
                 sort={"chieu": "tang", "so_luong_nguyen_van": "thấp nhất"})
P_OEE_THUONG = tk.ticket("oee", metrics=["oee"], tf=_T8, group_by=["line"])
P_LOSS = tk.ticket("dung_may", metrics=["loss_minutes"], tf=_T8, group_by=["equipment"],
                  sort={"chieu": "giam", "so_luong_nguyen_van": "nhiều nhất"})
P_LOSS_T7 = tk.ticket("dung_may", metrics=["loss_minutes"], tf=_T7, group_by=["equipment"],
                     sort={"chieu": "giam", "so_luong_nguyen_van": "lâu nhất"})
P_LOSS_THUONG = tk.ticket("dung_may", metrics=["loss_minutes"], tf=_T8, group_by=["equipment"])
P_LOI = tk.ticket("loi", metrics=["defect_count"], tf=_T8, group_by=["line"],
                 sort={"chieu": "giam", "so_luong_nguyen_van": "nhiều nhất"})
P_ABOUT_OEE_CAO = tk.render_result(metrics=["oee"], sort={"chieu": "giam", "so_luong_nguyen_van": "cao nhất"})
P_ABOUT_TRONG = tk.render_result()


def _kiem_d(client, tien_to="b53e1-d"):
    out = []
    Planner.rows, Planner.decision, Planner.ghi_chu = H12, DEC_OEE, SO_VO_LY
    code, body = ask(client, "line nào thấp nhất tháng 8/2026?", P_OEE, tien_to + "1")
    txt = str(body.get("chat_text") or "")
    out.append(("D1 OEE thap nhat -> 200, bang 5 dong (%s, %d)" % (
        code, len((body.get("planner_result") or {}).get("data") or [])),
        code == 200 and len((body.get("planner_result") or {}).get("data") or []) == 5))
    phan_tl = "\n".join(ln for ln in txt.splitlines() if not ln.startswith("ℹ️"))
    out.append(("D1 tat dinh CA01 74,74%%, ngoai dong canh bao khong nhac line khac (%s)" % txt[:300],
                "74,74%" in phan_tl and chi_mot(phan_tl, "CA01", LINES_TMS)))
    out.append(("D1 giu dong canh bao 'ℹ️ Số vô lý' (%s)" % txt[:200], "ℹ️ Số vô lý: BA00" in txt))
    out.append(("D1 0 luot LLM nhan xet (%s)" % LLM_GOI, LLM_GOI == []))
    Planner.ghi_chu = None
    Planner.rows, Planner.decision = H04, DEC_LOSS
    code, body = ask(client, "máy nào dừng nhiều nhất tháng 8/2026?", P_LOSS, tien_to + "2")
    txt = str(body.get("chat_text") or "")
    out.append(("D2 may dung nhieu nhat -> TMS-024-0001, 0 LLM (%s | %s)" % (txt[:200], LLM_GOI),
                code == 200 and chi_mot(txt, "TMS-024-0001", MA_H04) and LLM_GOI == []))
    Planner.rows, Planner.decision = H14, DEC_LOSS_DJ
    code, body = ask(client, "máy nào dừng lâu nhất tháng 7/2026?", P_LOSS_T7, tien_to + "3", factory="DJVN")
    txt = str(body.get("chat_text") or "")
    out.append(("D3 DJVN may dung lau nhat -> Balance 085B (%s | %s)" % (txt[:200], LLM_GOI),
                code == 200 and chi_mot(txt, "0605GB03-085-0001", MA_H14) and LLM_GOI == []))
    Planner.rows, Planner.decision = H11, DEC_LOI
    code, body = ask(client, "line nào bị lỗi nhiều nhất tháng 8/2026?", P_LOI, tien_to + "4")
    txt = str(body.get("chat_text") or "")
    out.append(("D4 loi nhieu nhat -> MO01 313 (%s | %s)" % (txt[:200], LLM_GOI),
                code == 200 and chi_mot(txt, "MO01", LINES_TMS) and "313" in txt and LLM_GOI == []))
    # Hoi tren bang cu entity oee (nhanh about_result)
    sid = tien_to + "5"
    GFC.store["session:%s:last_result" % sid] = copy.deepcopy(H12)
    GFC.store["session:%s:last_result_cat" % sid] = False
    code, body = ask(client, "line nào cao nhất?", P_ABOUT_OEE_CAO, sid,
                     saved={"factory_code": "TMS", "last_time_from": "2026-08-01", "last_time_to": "2026-08-31",
                            "last_entity": "oee"})
    txt = str(body.get("chat_text") or "")
    out.append(("D5 bang cu oee -> BA00 460,96%% tat dinh (%s | %s)" % (txt[:200], LLM_GOI),
                code == 200 and chi_mot(txt, "BA00", LINES_TMS) and "460,96%" in txt and LLM_GOI == []))
    return out


def phan_d():
    client = TestClient(appmod.app, raise_server_exceptions=False)
    MES_GOI.clear()
    for ten, ok in _kiem_d(client):
        check(ten, ok)
    # Ke hoach co limit <= so dong -> bang cat -> LLM
    Planner.rows, Planner.decision = H04, dict(DEC_LOSS, limit=5)
    code, body = ask(client, "máy nào dừng nhiều nhất tháng 8/2026?", P_LOSS, "b53e1-d6")
    check("D6 limit 5 -> LLM (%s)" % LLM_GOI, code == 200 and "analysis" in LLM_GOI)
    # Cau thuong (khong phai "nhat") -> van LLM
    Planner.rows, Planner.decision = H12, DEC_OEE
    code, body = ask(client, "OEE theo line tháng 8/2026", P_OEE_THUONG, "b53e1-d7")
    check("D7 cau thuong -> LLM (%s)" % LLM_GOI, code == 200 and "analysis" in LLM_GOI)
    # Cau "nhat" khong phai xep hang -> van LLM
    Planner.rows, Planner.decision = H04, DEC_LOSS
    code, body = ask(client, "máy nào dừng ít nhất 3 ngày tháng 8/2026?", P_LOSS_THUONG, "b53e1-d8")
    check("D8 'it nhat 3 ngay' -> LLM (%s)" % LLM_GOI, code == 200 and "analysis" in LLM_GOI)
    # Bang cu bi cat -> LLM
    sid = "b53e1-d9"
    GFC.store["session:%s:last_result" % sid] = copy.deepcopy(H12)
    GFC.store["session:%s:last_result_cat" % sid] = True
    code, body = ask(client, "line nào cao nhất?", P_ABOUT_TRONG, sid,
                     saved={"factory_code": "TMS", "last_time_from": "2026-08-01", "last_time_to": "2026-08-31",
                            "last_entity": "oee"})
    check("D9 bang cu bi cat -> LLM (%s)" % LLM_GOI, code == 200 and "about" in LLM_GOI)
    check("D10 khong luot MES nao (%s)" % MES_GOI[:3], MES_GOI == [])


# ============================================================================ E. bo cham + dap an
def _resp(text, rows=None):
    return {"chat_text": text, "planner_result": {"data": rows or []}, "decision": {"filters": {}}, "blocks": []}


TMP = tempfile.mkdtemp(prefix="b53e1_")


def _write_snap(fac, path, params, rows_):
    d = os.path.join(TMP, "snap", fac)
    os.makedirs(d, exist_ok=True)
    n = len(os.listdir(d))
    with gzip.open(os.path.join(d, "%03d.json.gz" % n), "wt", encoding="utf-8") as f:
        json.dump({"path": path, "params": params, "body": json.dumps({"data": {"content": rows_}})}, f)


def _pd(pk, line, qty, date="2026-08-03", sym="S1"):
    # Dang that cua process-defect/search-v2: pk / factoryPk ngoai = null, ban ghi loi boc trong processDefect
    return {"pk": None, "factoryPk": None, "qty": None,
            "processDefect": {"factoryPk": pk, "defectDate": date, "defectQty": qty,
                              "defectSymptomDetail": {"code": sym, "name": "ten " + sym},
                              "workStation": {"process": {"code": "P-" + line, "line": {"code": line}}}}}


def phan_e():
    # --- B53e5: dong ℹ️
    old_snap = exp.SNAP_DIR
    exp.SNAP_DIR = os.path.join(TMP, "snap")
    exp._INDEX.clear()
    P8 = [["from", "2026-08-01"], ["to", "2026-08-31"]]
    _write_snap("FX", "/api/rest/v1/productOrder/khong-dung", P8, [])
    _write_snap("FX", "/api/rest/v1/productionOrder/search", P8,
                [{"factoryPk": "po%d" % i, "planDate": "2026-08-02", "line": {"code": c, "name": "Ten " + c},
                  "planQty": 10, "actualQty": a, "prodOrderNo": "PO%d" % i, "tactTime": 60}
                 for i, (c, a) in enumerate([("L1", 1), ("L2", 9), ("L3", 5), ("L4", 7)])])
    canh_bao = ("ℹ️ Số vô lý: L2 OP 300% > 100%; L3 OP 200% > 100%; L4 OP 150% > 100%; kiểm tra lịch làm việc.\n"
                "ℹ️ FX: line L2, L3, L4 có OP vượt 100 %.\n\nLine đạt kế hoạch thấp nhất là L1: 10%.")
    spec = {"fn": "prod_by_line", "args": {"d_from": "2026-08-01", "d_to": "2026-08-31"}, "metric": "actual",
            "order": "asc", "kind": "line"}
    ck = run_eval.Checker({"factory": "FX"}, _resp(canh_bao))
    check("E1 canh bao ℹ️ liet ke 3 line, tra loi chi L1 -> DAT (%s)" % ck.chi_ra_top(spec), ck.chi_ra_top(spec) == [])
    lk = "Line thấp nhất là L1: 10%. Tiếp theo L3, L4 và L2."
    ck = run_eval.Checker({"factory": "FX"}, _resp(lk))
    check("E2 liet ke that ngoai ℹ️ van SAI", any("liet ke them" in e for e in ck.chi_ra_top(spec)))
    ck = run_eval.Checker({"factory": "FX"}, _resp("ℹ️ L1 ghi chu\nLine thấp nhất: không rõ."))
    check("E3b top chi trong ℹ️ -> 'co chi ra' van tinh tren ca loi (khong them loi 'khong chi ra')",
          not any("khong chi ra" in e for e in ck.chi_ra_top(spec)))
    ck = run_eval.Checker({"factory": "FX"}, _resp("Line thấp nhất L1. Ghi chú: ℹ️ L2, L3, L4 lệch"))
    check("E4 ℹ️ o GIUA dong khong bi bo -> van SAI", any("liet ke them" in e for e in ck.chi_ra_top(spec)))
    ck = run_eval.Checker({"factory": "FX"}, _resp("   ℹ️ L2 L3 L4 vô lý\nLine thấp nhất là L1."))
    check("E5 ℹ️ sau khoang trang dau dong van la dong canh bao", ck.chi_ra_top(spec) == [])
    # nhanh khong fn: liet ke trong ℹ️ khong tinh, ngoai ℹ️ van tinh
    ck = run_eval.Checker({"factory": "FX"}, _resp(canh_bao))
    e6 = ck.chi_ra_top({"kind": "line"})
    check("E6 khong fn + canh bao ℹ️ -> chi ghi chu chua cham (%s)" % e6,
          all(x.startswith(run_eval.UNSCORED_TAG) for x in e6))
    ck = run_eval.Checker({"factory": "FX"}, _resp(lk))
    check("E7 khong fn + liet ke that -> SAI khong tien to",
          any(not x.startswith(run_eval.UNSCORED_TAG) for x in ck.chi_ra_top({"kind": "line"})))
    # numbers top:1 cung qua _singled
    ck = run_eval.Checker({"factory": "FX"}, _resp(canh_bao.replace("L1: 10%", "L2: 90%").replace(
        "ℹ️ Số vô lý: L2", "ℹ️ Số vô lý: L1"), rows=[{"lineCode": c, "totalActualQty": a} for c, a in
                                                   (("L1", 1), ("L2", 9), ("L3", 5), ("L4", 7))]))
    e8 = ck.numbers({"fn": "prod_by_line", "args": {"d_from": "2026-08-01", "d_to": "2026-08-31"},
                     "key_col": "lineCode", "top": 1, "map": {"actual": "totalActualQty"}})
    check("E8 numbers top 1: ten trong ℹ️ khong tinh liet ke (%s)" % e8, e8 == [])
    check("E9 _bo_dong_canh_bao chi bo dong dau ℹ️",
          run_eval._bo_dong_canh_bao("ℹ️ a\nb ℹ️ c\n  ℹ️ d\ne") == "b ℹ️ c\ne")

    # --- dap an defect_by_line / oee_by_line tren snapshot gia
    _write_snap("FX", "/api/rest/v1/process-defect/search-v2", P8,
                [_pd("FX-1", "L1", None), _pd("FX-2", "L1", 3.0), _pd("FX-3", "L2", None),
                 _pd("FX-4", "L2", 0.0), _pd("FX-9", "L3", 2.0, date="2026-09-02")])
    _write_snap("FX", "/api/rest/v1/process-defect/search-v2", P8, [_pd("FX-1", "L1", None)])  # ban ghi lap
    exp._INDEX.clear()
    dl = exp.defect_by_line("FX", "2026-08-01", "2026-08-31")
    check("E10 defect_by_line doc processDefect, bo trung, null=1, 0 giu 0, bo ngoai ky (%s)" % dl,
          dl == {"L1": {"count": 4.0}, "L2": {"count": 1.0}})
    ds = exp.defect_by_symptom("FX", "2026-08-01", "2026-08-31")
    check("E11 defect_by_symptom doc defectSymptomDetail (%s)" % ds, ds == {"S1": {"count": 5.0}})
    check("E12 compute defect_by_line", exp.compute("defect_by_line", "FX",
                                                    {"d_from": "2026-08-01", "d_to": "2026-08-31"}) == dl)

    def cal(pk, pc, line, date, shift, minutes):
        return {"workCalendarSummaryItem": [{"factoryPk": pk, "workDate": date, "workTime": minutes,
                                             "shift": {"name": shift},
                                             "process": {"code": pc, "line": {"code": line}}}]}
    _write_snap("FX", "/api/rest/v1/work-calendar/search", P8,
                [cal("c1", "P-L1", "L1", "2026-08-03", "SHIFT 1", 400), cal("c2", "Q-L1", "L1", "2026-08-03",
                                                                          "SHIFT 1 ( 12h)", 450),
                 cal("c3", "P-L2", "L2", "2026-08-03", "SHIFT 1", 500), cal("c4", "P-L2", "L2", "2026-09-03",
                                                                          "SHIFT 1", 999)])
    _write_snap("FX", "/api/rest/v1/production/search-v2", P8,
                [{"factoryPk": "l1", "lossTime": 3000, "workStation": {"process": {"code": "P-L1",
                                                                                    "line": {"code": "L1"}}}},
                 {"factoryPk": "l2", "lossTime": -60, "workStation": {"process": {"code": "P-L2"}}},
                 {"factoryPk": "l3", "lossTime": 90000, "workStation": {"process": {"code": "P-L2"}}}])

    def scan(sn, line, po, qty, date="2026-08-03", **kw):
        r = {"serialNo": sn, "productionTime": date + "T01:00:00Z", "prodOrderNo": po, "lineCode": line,
             "serialQty": qty, "actualDate": date, "finalYn": "Y", "tactTime": None}
        r.update(kw)
        return r
    _write_snap("FX", "/api/rest/v1/production-result/details/search", P8 + [["displayType", "actual"]],
                [scan("s1", "L1", "PO0", 100), scan("s2", "L1", "PO0", 100), scan("s1", "L1", "PO0", 100),
                 scan("s3", "L2", "PO1", 300), scan("s4", "L2", "PO1", 5, cancelReason="huy"),
                 scan("s5", "L2", "PO1", 7, finalYn="N"), scan("s6", "L2", "PO1", 9, date="2026-09-01"),
                 scan("s7", "L3", "POX", 10)])
    exp._INDEX.clear()
    oe = exp.oee_by_line("FX", "2026-08-01", "2026-08-31")
    l1, l2 = oe.get("L1") or {}, oe.get("L2") or {}
    # L1: lich max(400, 450)=450 (cung line-ngay-ca, bo "( 12h)"); dung 50 phut -> van hanh 400; OA 88,89;
    # ideal 200 x 60 s / 60 = 200 phut -> OP 50; OQ (200-4)/200 = 98 -> OEE 43,56
    check("E13 oee_by_line L1 (%s)" % l1, abs(l1.get("oa", 0) - 400 / 450 * 100) < 1e-9
          and abs(l1.get("op", 0) - 50.0) < 1e-9 and abs(l1.get("oq", 0) - 98.0) < 1e-9
          and abs(l1.get("oee", 0) - (400 / 450 * 100) * 50 * 98 / 10000) < 1e-9)
    # L2: lich 500 (bo ngay ngoai ky), dung am / > 24h bi loai -> OA 100; OP 300 x 60 / 60 / 500 = 60%; OQ 1 loi
    check("E14 oee_by_line L2 bo dung am / >24h, quet huy / finalYn N / ngoai ky (%s)" % l2,
          l2.get("oa") == 100.0 and abs(l2.get("op", 0) - 60.0) < 1e-9 and l2.get("actual") == 300.0)
    check("E15 L3 khong lich, khong tact -> OEE None (%s)" % oe.get("L3"), (oe.get("L3") or {}).get("oee") is None)
    ck = run_eval.Checker({"factory": "FX"}, _resp("Line có OEE thấp nhất là L1: OEE 43,56%."))
    sp_oee = {"fn": "oee_by_line", "args": {"d_from": "2026-08-01", "d_to": "2026-08-31"}, "metric": "oee",
              "order": "asc", "where_positive": "oee", "kind": "line"}
    check("E16 chi_ra_top fn oee_by_line: L1 dat, L3 (None) khong vao xep hang (%s)" % ck.chi_ra_top(sp_oee),
          ck.chi_ra_top(sp_oee) == [])
    ck = run_eval.Checker({"factory": "FX"}, _resp("Line có OEE thấp nhất là L2."))
    check("E17 chi sai line -> SAI", ck.chi_ra_top(sp_oee) != [])
    sp_loi = {"fn": "defect_by_line", "args": {"d_from": "2026-08-01", "d_to": "2026-08-31"}, "metric": "count",
              "order": "desc", "kind": "line"}
    ck = run_eval.Checker({"factory": "FX"}, _resp("Line bị lỗi nhiều nhất là L1: 4 lỗi."))
    check("E18 chi_ra_top fn defect_by_line -> L1 dat", ck.chi_ra_top(sp_loi) == [])
    exp.SNAP_DIR = old_snap
    exp._INDEX.clear()

    # --- YAML: H11.2 / H12.2 nay co fn dap an
    cases_h, chains = run_eval.load_suite(os.path.join(EVAL_DIR, "cases_hoithoai.yaml"))
    luot = {}
    for ch in chains:
        for i, t in enumerate(ch.get("turns") or []):
            luot["%s.%d" % (ch["id"], i + 1)] = t
    for tid, fn in (("H11.2", "defect_by_line"), ("H12.2", "oee_by_line")):
        sp = ((luot.get(tid) or {}).get("expect") or {}).get("chi_ra_top") or {}
        check("E19 %s chi_ra_top fn = %s (%s)" % (tid, fn, sp), sp.get("fn") == fn and fn in exp.CALCULATORS)

    # --- snapshot that (gitignore): co thi kiem dap an H11.2 / H12.2
    snap = os.environ.get("SUN_EVAL_SNAP_DIR") or exp.SNAP_DIR
    if os.path.isdir(os.path.join(snap, "TMS")):
        exp.SNAP_DIR = snap
        exp._INDEX.clear()
        dl = exp.defect_by_line("TMS", "2026-08-01", "2026-08-31")
        check("E20 snapshot that: loi T8 MO01 313 (%s)" % dl, (dl.get("MO01") or {}).get("count") == 313.0
              and max(dl, key=lambda k: dl[k]["count"]) == "MO01")
        oe = {k: v for k, v in exp.oee_by_line("TMS", "2026-08-01", "2026-08-31").items() if v.get("oee")}
        ca = round((oe.get("CA01") or {}).get("oee") or 0, 2)
        check("E21 snapshot that: OEE T8 thap nhat CA01 74,74 (%s)" % ca,
              ca == 74.74 and min(oe, key=lambda k: oe[k]["oee"]) == "CA01")
        exp.SNAP_DIR = old_snap
        exp._INDEX.clear()
    else:
        print("BO QUA E20-E21: khong co snapshot that (%s)" % snap)


# ============================================================================ F. dot bien
def _nap_dot_bien(thu_muc, ten, sua):
    src = open(os.path.join(BACKEND, "app", "ai", "chi_ra_top.py"), encoding="utf-8").read()
    moi = sua(src)
    if moi == src:
        return None
    p = os.path.join(thu_muc, ten + ".py")
    with open(p, "w", encoding="utf-8") as f:
        f.write(moi)
    spec = importlib.util.spec_from_file_location(ten, p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def phan_f():
    d = tempfile.mkdtemp(prefix="b53e1_dotbien_")
    try:
        m = _nap_dot_bien(d, "crt_dao", lambda s: s.replace(
            'dinh = min(lam.values()) if spec["order"] == "asc" else max(lam.values())',
            'dinh = max(lam.values()) if spec["order"] == "asc" else min(lam.values())'))
        check("F1 dot bien dao min/max ap duoc", m is not None)
        if m:
            sai = [t for t, ok in _kiem_b(m) if not ok]
            check("F1 dao min/max -> B phai do (%d ca do)" % len(sai), len(sai) >= 5)
        # F2 retired (E312): the allow-list code inside deleted nhan_dien_chi_so
        # ("if t not in cho_phep ...") no longer exists in chi_ra_top.py.
        nguon = open(os.path.join(BACKEND, "app", "ai", "chi_ra_top.py"), encoding="utf-8").read()
        check("F2 code goc da xoa (cho_phep/_TU_KY khong con)",
              "cho_phep" not in nguon and "_TU_KY" not in nguon)
    finally:
        shutil.rmtree(d, ignore_errors=True)


logging.disable(logging.CRITICAL)
install()
try:
    phan_a()
    phan_b()
    phan_c()
    phan_d()
    phan_e()
    phan_f()
finally:
    restore()
    shutil.rmtree(TMP, ignore_errors=True)
    logging.disable(logging.NOTSET)

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
