# -*- coding: utf-8 -*-
"""MUSE-NEN-N3v3 — ghi chu cat chieu group_by trong _dat_nhieu_line phai di qua khung_tra_loi.

De-bai: cau ghi chu (vi/ko/en) nam o khung, app.py chi goi khoa; khong them ngoai le bai56,
khong sua ratchet bai59. Moi ngon ngu co >= 1 ca: ktl.cau truc tiep + data_notes.warnings
(theo dung duong app.py dung: data_notes.ghi_cau -> warnings).
"""
import os
import re
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
from app.ai import khung_tra_loi as ktl
from app.adapters import data_notes
fails = 0
total = 0
def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("  SAI:", name, info)
def co_hangul(s):
    return any(0xAC00 <= ord(c) <= 0xD7A3 for c in s)
GIU, MAT = "equipment", "shift"
# --- 1) khoa khung ton tai, du 3 ngon ngu, giu nguyen tham so chieu ---
vi = ktl.cau("nlc_gom_line", "vi", giu=GIU, mat=MAT)
en = ktl.cau("nlc_gom_line", "en", giu=GIU, mat=MAT)
ko = ktl.cau("nlc_gom_line", "ko", giu=GIU, mat=MAT)
check("ktl-vi", "gom theo line" in vi and GIU in vi and MAT in vi and not co_hangul(vi), vi)
check("ktl-en", "grouped by line" in en and GIU in en and MAT in en and not co_hangul(en), en)
check("ktl-ko", co_hangul(ko) and GIU in ko and MAT in ko and "gom theo line" not in ko and "grouped by line" not in ko, ko)
check("ktl-khac-nhau", len({vi, en, ko}) == 3, (vi, en, ko))
# --- 2) app.py: khoi _dat_nhieu_line chi goi khoa, khong con chuoi cung ---
with open(os.path.join(BACKEND, "app/app.py"), encoding="utf-8") as fh:
    src = fh.read()
check("app-goi-khoa", 'ghi_cau("nlc_gom_line", giu=_giu, mat=_mat)' in src, "")
check("app-khong-chuoi-en", "Results are grouped by line and" not in src, "")
check("app-khong-chuoi-han", "기준으로 그룹화됩니다" not in src, "")
# --- 3) data_notes: ghi_cau -> warnings theo dung ngon ngu cau hoi ---
def lay(lang, is_vi):
    data_notes.begin()
    data_notes.ghi_cau("nlc_gom_line", giu=GIU, mat=MAT)
    out = [x for x in data_notes.warnings(is_vi, False, lang=lang) if GIU in x]
    return out[0] if out else ""
w_vi = lay("vi", True)
w_en = lay("en", False)
w_ko = lay("ko", False)
check("dn-vi", "gom theo line" in w_vi and not co_hangul(w_vi), w_vi)
check("dn-en", "grouped by line" in w_en and not co_hangul(w_en), w_en)
check("dn-ko", co_hangul(w_ko) and "grouped by line" not in w_ko, w_ko)
print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
