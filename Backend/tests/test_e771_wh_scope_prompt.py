# -*- coding: utf-8 -*-
"""KHOAN-E771-M4-PROMPT-WH-SCOPE-V2 (M4, GS E771 + GS E772): R3.5 moi + desc nhap_kho moi.

Ky vong lay tu de bai (khong lay tu code dang kiem): R3.5 nguyen van moi (426 ky tu; GS E782 "only when this message asks"),
desc nhap_kho moi co trong prompt that (_sys), '(mac dinh nhap mua)' khong con,
tong spec <= 24100, va doi chung kiem_khung giu gia tri pham_vi LLM da neu
(mua / san_xuat / khach_hang) + khung rong khi khong neu. Vi du tu viet tay,
khong trung fixtures hoi_quy_chat_that / D11-19..24.

Run: python tests/test_e771_wh_scope_prompt.py (from the Backend directory).
"""
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(TESTS_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.planner import prompt_build as pb  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

fails = 0
cases = 0


def check(name, cond, extra=""):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)
    else:
        print("DUNG", name)


R35_NEW = ("Fill a scope value when the message states one from the chosen tool's scope list (`pham_vi`). "
           "Infer from meaning: loai_nhap supplier=mua, production=san_xuat; loai_doi_tac customer=khach_hang, supplier-return=nha_cung_cap, internal=noi_bo; unstated empty. "
           "Fill `hien_thi` only when this message asks. "
           "A multi-value scope key with several values stated gets one pham_vi item per value (same khoa), each with its own nguyen_van.")


def _find_r35(doc):
    for sec in doc.get("sections") or []:
        for rule in (sec.get("rules") or []):
            if rule.get("id") == "R3.5":
                return str(rule.get("text"))
    return ""


# --- R3.5 trong spec va prompt that ------------------------------------------
_spec = pb.load_spec()
check("R3.5 la nguyen van moi (426 ky tu)", _find_r35(_spec) == R35_NEW and len(R35_NEW) == 426, str(len(R35_NEW)))
_prompt = pb.build_system_prompt()
check("prompt chua cau suy luan loai_nhap", "Infer from meaning: loai_nhap supplier=mua, production=san_xuat" in _prompt)
check("prompt chua anh xa loai_doi_tac", "loai_doi_tac customer=khach_hang, supplier-return=nha_cung_cap, internal=noi_bo" in _prompt)
check("prompt chua unstated empty", "unstated empty" in _prompt)
check("prompt chua hien_thi gon", "Fill `hien_thi` only when this message asks" in _prompt)
check("prompt chua cau multi-value", "A multi-value scope key with several values stated gets one pham_vi item per value (same khoa), each with its own nguyen_van" in _prompt)
check("prompt khong con cau hien_thi cu", "Fill display settings in `hien_thi`" not in _prompt)
check("tong spec <= 24100", 0 < len(_prompt) <= 24100, "%d chars" % len(_prompt))
_stats = pb.section_stats()
# E788: parameters 3480 -> 3524 (R3.8 -32, extra -78, drill +154).
check("parameters 3524/3539", _stats["parameters"]["chars"] == 3524 and not _stats["parameters"]["over_budget"], str(_stats["parameters"]))

# --- desc nhap_kho moi trong prompt that (_sys) ------------------------------
_msgs = ts._build_messages("san luong hom qua", {"factory_code": "FAC01", "history": []}, "vi", khung=True, thoi_gian=True)
_sys = _msgs[0]["content"]
check("sys chua desc nhap_kho moi", "nhap_kho" in _sys and "loai nhap dien tu nghia cau" in _sys)
check("sys khong con mac dinh nhap mua", "(mac dinh nhap mua)" not in _sys)
check("sys+usr duoi 12450", len(_sys) + len(_msgs[1]["content"]) < 12450, "%d" % (len(_sys) + len(_msgs[1]["content"])))

# --- doi chung: kiem_khung giu pham_vi LLM da neu, rong khi khong neu --------


def frame(question, tool="nhap_kho", pham_vi=None):
    obj = {"kind": "data", "tool": tool, "args": {}, "missing": [],
           "khung": {"loai_cau": "data", "chu_the": "he_thong", "pham_vi": pham_vi or {},
                     "chua_hieu": [], "tham_chieu_cau_truoc": False}}
    return kiem_khung(obj, question, {}) or {}


def scope(k, key):
    return (k.get("pham_vi") or {}).get(key)


k = frame("mua hang nhap kho sang nay", pham_vi={"loai_nhap": {"gia_tri": "mua", "nguyen_van": "mua hang"}})
check("giu mua", (scope(k, "loai_nhap") or {}).get("gia_tri") == "mua", str(scope(k, "loai_nhap")))
k = frame("nhap san xuat sang nay", pham_vi={"loai_nhap": {"gia_tri": "san_xuat", "nguyen_van": "nhap san xuat"}})
check("giu san_xuat", (scope(k, "loai_nhap") or {}).get("gia_tri") == "san_xuat", str(scope(k, "loai_nhap")))
k = frame("xuat kho cho khach hang sang nay", tool="xuat_kho", pham_vi={"loai_doi_tac": {"gia_tri": "khach_hang", "nguyen_van": "khach hang"}})
check("giu khach_hang", (scope(k, "loai_doi_tac") or {}).get("gia_tri") == "khach_hang", str(scope(k, "loai_doi_tac")))
k = frame("nhap kho sang nay")
check("khong neu thi rong", scope(k, "loai_nhap") is None, str(scope(k, "loai_nhap")))
k = frame("xuat kho mua hang sang nay", tool="xuat_kho", pham_vi={"loai_nhap": {"gia_tri": "mua", "nguyen_van": "mua hang"}})
check("loai_nhap khong thuoc xuat_kho", scope(k, "loai_nhap") is None, str(scope(k, "loai_nhap")))

print(("DAT - 0 loi / %d ca" % cases) if not fails else ("HONG - %d loi / %d ca" % (fails, cases)))
sys.exit(1 if fails else 0)
