# -*- coding: utf-8 -*-
"""AST guard: chi_ra_top no longer defines nhan_dien / nhan_dien_chi_so.

KHOAN-E312-CHI-RA-TOP-XOA-V1: the two question-parsing functions were deleted;
specs now come only from nhan_dien_tu_phieu (turn ticket). This test parses the
module source (no import, no product tables, no word lists) and fails if either
deleted name is defined again, or if a helper constant used only by them comes back.
Restoring one deleted function must turn this test red (verified by mutation run).

Run: python3 tests/test_b53b2_xoa_nhan_dien.py (from the Backend directory).
"""
import ast
import os
import sys

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(TESTS_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

TARGET = os.environ.get("CHI_RA_TOP_PATH") or os.path.join(BACKEND_DIR, "app", "ai", "chi_ra_top.py")

fails = 0
cases = 0


def check(name, cond, extra=""):
    global fails, cases
    cases += 1
    if cond:
        print("DUNG %s" % name)
    else:
        fails += 1
        print("SAI  %s %s" % (name, extra))


src = open(TARGET, encoding="utf-8").read()
tree = ast.parse(src)
defs = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
assigned = set()
for n in tree.body:
    if isinstance(n, ast.Assign):
        for t in n.targets:
            if isinstance(t, ast.Name):
                assigned.add(t.id)

DELETED_FUNCS = ("nhan_dien", "nhan_dien_chi_so")
DELETED_CONSTS = ("_CAU_TOI_DA", "_VI_HOI_LINE", "_EN_HOI_LINE", "_LOAI", "_CO_DAT",
    "_GIAM", "_DAT_KH", "_SAN_LUONG", "_THAP", "_CAO", "_MA_TRONG_CAU", "_KY_VIET_TAT",
    "_VI_HOI_MAY", "_EN_HOI_MAY", "_TU_CHUNG", "_TU_KY", "_TACH_TU", "_CS_GIAM",
    "_CS_TANG", "_CS_MO_HO_THAP", "_CS_MO_HO_CAO", "_CS_DIEU_KIEN", "_CS_LAN", "_CS_PHUT")
KEPT_FUNCS = ("nhan_dien_tu_phieu", "tra_loi", "tra_loi_chi_so", "ma_doi_tuong_hop_le",
    "doi_tuong_top", "_chuan")

for name in DELETED_FUNCS:
    check("deleted function %s is not defined" % name, name not in defs)
for name in DELETED_CONSTS:
    check("deleted helper %s is not defined" % name, name not in assigned)
for name in KEPT_FUNCS:
    check("kept function %s is still defined" % name, name in defs)
check("no reference to nhan_dien_chi_so remains", "nhan_dien_chi_so" not in src)
check("nhan_dien appears only as nhan_dien_tu_phieu",
      src.count("nhan_dien") == src.count("nhan_dien_tu_phieu"))

print("DAT — 0 loi / %d ca" % cases if not fails else "HONG — %d loi / %d ca" % (fails, cases))
sys.exit(1 if fails else 0)
