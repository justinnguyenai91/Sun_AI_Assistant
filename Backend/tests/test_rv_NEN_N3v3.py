# -*- coding: utf-8 -*-
"""MUSE-R-NEN-N3v3 — test cham cheo (reviewer M1, chi them file nay).

Kiem hanh vi cua khoa ghi chu cat chieu group_by (nlc_gom_line) ma bai M2 them:
voi 6 cap chieu giu/bo lay tu ten chieu that trong repo (model, shift, equipment),
moi cap phai tra dung ngon ngu cau hoi qua ca 2 duong: ktl.cau truc tiep va
data_notes.ghi_cau -> warnings. Ngon ngu duoc nhan dien bang bang chu
(Hangul / dau tieng Viet), khong so sanh chuoi mau cua san pham, khong doc ma nguon.
Tren ma TRUOC (goc, chua co khoa) bo nay phai DO: khoa khong ton tai.
"""
import os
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
        print("  SAI:", name, str(info)[:200])


def co_hangul(s):
    return any(0xAC00 <= ord(c) <= 0xD7A3 for c in s)


DAU_VIET = set("àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờởỡợùúủũụưừứửữựỳýỷỹỵđ")


def co_dau_viet(s):
    return any(c.lower() in DAU_VIET for c in s)


# 6 cap (giu, mat) chua duoc bai M2 liet ke; ten chieu that trong repo.
CAP = [
    ("model", "shift"),
    ("equipment", "model"),
    ("shift", "equipment"),
    ("model, equipment", "shift"),
    ("equipment", "model, shift"),
    ("shift", "model"),
]

for giu, mat in CAP:
    ten = "giu=%s mat=%s" % (giu, mat)
    try:
        vi = ktl.cau("nlc_gom_line", "vi", giu=giu, mat=mat)
        en = ktl.cau("nlc_gom_line", "en", giu=giu, mat=mat)
        ko = ktl.cau("nlc_gom_line", "ko", giu=giu, mat=mat)
    except Exception as exc:  # khoa chua ton tai tren ma TRUOC -> DO
        check("ktl-ton-tai " + ten, False, exc)
        continue
    for lang, txt in (("vi", vi), ("en", en), ("ko", ko)):
        check("ktl-chua-chieu " + ten + " " + lang, giu in txt and mat in txt, txt)
    check("ktl-vi-dung-ngon-ngu " + ten, co_dau_viet(vi) and not co_hangul(vi), vi)
    check("ktl-en-dung-ngon-ngu " + ten, not co_hangul(en) and not co_dau_viet(en), en)
    check("ktl-ko-dung-ngon-ngu " + ten, co_hangul(ko) and not co_dau_viet(ko), ko)
    check("ktl-3-ban-khac-nhau " + ten, len({vi, en, ko}) == 3, "")
    # Duong data_notes: ghi_cau -> warnings theo ngon ngu cau hoi.
    for lang, is_vi in (("vi", True), ("en", False), ("ko", False)):
        data_notes.begin()
        data_notes.ghi_cau("nlc_gom_line", giu=giu, mat=mat)
        outs = [x for x in data_notes.warnings(is_vi, False, lang=lang) if giu in x]
        txt = outs[0] if outs else ""
        check("dn-" + lang + " " + ten, bool(txt) and mat in txt, txt)
        if lang == "vi":
            check("dn-vi-dung-ngon-ngu " + ten, co_dau_viet(txt) and not co_hangul(txt), txt)
        elif lang == "en":
            check("dn-en-dung-ngon-ngu " + ten, not co_hangul(txt) and not co_dau_viet(txt), txt)
        else:
            check("dn-ko-dung-ngon-ngu " + ten, co_hangul(txt) and not co_dau_viet(txt), txt)

print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
