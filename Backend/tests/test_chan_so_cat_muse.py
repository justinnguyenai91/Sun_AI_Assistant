# -*- coding: utf-8 -*-
"""MUSE-C10 - chan_so.py: cat 40 bo cach cuoi, bo Cf/Cs, gom lam sach vao _ten.
Chay: python3 tests/test_chan_so_cat_muse.py  (tu thu muc Backend). Offline.
"""
import copy
import io
import os
import random
import re
import sys
import unicodedata

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.ai import chan_so, kiem_so, nhan_dinh  # noqa: E402

fails = []
total = [0]


def check(name, cond):
    total[0] += 1
    if not cond:
        fails.append(name)
        print("SAI ", name)


BANG = [{"lineCode": "L1", "totalPlanQty": 200, "totalActualQty": 100},
        {"lineCode": "L2", "totalPlanQty": 100, "totalActualQty": 80}]


def _nd_xep(cao, thap, chi_so="plan_attainment"):
    nd = nhan_dinh.nhan_dinh(copy.deepcopy(BANG), "production", ("2026-10-01", "2026-10-15"),
                             {"factory": "TMS", "from": "2026-10-01", "to": "2026-10-15"}, "TMS")
    nd = copy.deepcopy(nd)
    nd["xep_hang"] = [{"chi_so": chi_so, "khoa": "lineCode", "cao_nhat": cao, "thap_nhat": thap}]
    return nd


def _nguon(nd):
    kiem_so.begin()
    kiem_so.ghi_nguon(rows=copy.deepcopy(BANG), nhan_dinh=[nd, None])
    return kiem_so.nguon_payload({"planner_result": {"data": BANG}})


def _sach_cu(v):
    if v is None:
        return ""
    if not isinstance(v, str):
        v = str(v)
    return re.compile(r"[\s\x00-\x1f\x7f]+").sub(" ", v).strip()[:40]


# ---- lop 1: cat 40 roi bo cach cuoi ----
for nm, mo_ta in [
    ("A" * 39 + " " + "B" * 10, "cach o chi so 39"),
    ("A" * 38 + " " + "B" * 10, "cach o chi so 38"),
    ("A" * 39 + "  " + "B" * 10, "cach o chi so 39-40"),
    ("A" * 40 + " " + "B" * 10, "cach o chi so 40"),
    ("B" * 30 + " " * 20 + "C", "toan cach sau ky tu 30"),
    ("x" * 39 + "  y", "mau C7"),
    ("A" * 60, "ten 60 ky tu"),
    ("A" * 41, "ten 41 ky tu"),
]:
    s = chan_so._sach_ten(nm)
    check("cat40 %s: <= 40 (duoc %d)" % (mo_ta, len(s)), len(s) <= 40)
    check("cat40 %s: khong cach dau/cuoi" % mo_ta, s == s.strip())
check("cat40 cu the AA..+cach -> 39 A", chan_so._sach_ten("A" * 39 + " " + "B" * 10) == "A" * 39)
check("cat40 mau C7 -> 39 x", chan_so._sach_ten("x" * 39 + "  y") == "x" * 39)
nd = _nd_xep([("A" * 39 + " " + "B" * 10, 80.0)], [("L1", 50.0)])
dd = chan_so._dong_mau(nd, "vi")
check("dong mau ten cat: co dong", bool(dd))
check("dong mau ten cat: khong 2 cach lien", bool(dd) and "  " not in dd[-1])

# ---- lop 2: Cf/Cs bi BO ----
check("Cf ZWSP+ZWJ -> rong", chan_so._sach_ten("​‍") == "")
check("Cf BOM -> rong", chan_so._sach_ten("﻿") == "")
check("Cf RLO+LRO+PDF -> rong", chan_so._sach_ten("‮‪‬") == "")
check("FC+ZWSP+01 -> FC01", chan_so._sach_ten("FC​01") == "FC01")
check("A+RLO+B -> AB", chan_so._sach_ten("A‮B") == "AB")
check("surrogate le +abc -> abc", chan_so._sach_ten("\ud800abc") == "abc")
check("surrogate le giua chu", chan_so._sach_ten("A\ud800B") == "AB")
check("SHY U+00AD: L+SHY+1 -> L1", chan_so._sach_ten("L­1") == "L1")
check("ZWSP giua chu khong thanh cach", chan_so._sach_ten("A​B") == "AB")
check("ZWSP giua 2 cach van 1 cach", chan_so._sach_ten("A ​ B") == "A B")
s_em = chan_so._sach_ten("👨‍👩")
check("emoji ZWJ bi bo (danh doi chap nhan)", s_em == "👨👩" and "‍" not in s_em)
check("ZWJ la Cf", unicodedata.category("‍") == "Cf")
NFD = "é"
check("NFD co 2 ma diem, dau la Mn", len(NFD) == 2 and unicodedata.category("́") == "Mn")
check("Mn giu nguyen", chan_so._sach_ten(NFD) == NFD)
check("NFC giu nguyen", chan_so._sach_ten("é") == "é")
check("NBSP -> cach", chan_so._sach_ten("A B") == "A B")
check("U+2028 -> cach", chan_so._sach_ten("A B") == "A B")
check("U+3000 -> cach", chan_so._sach_ten("A　B") == "A B")
check("\\x85 -> cach", chan_so._sach_ten("AB") == "A B")
check("NBSP dau/cuoi bi bo", chan_so._sach_ten(" A ") == "A")
check("None -> rong", chan_so._sach_ten(None) == "")
check("so 123", chan_so._sach_ten(123) == "123")
check("so 1.5", chan_so._sach_ten(1.5) == "1.5")
check("bytes str() roi sach", chan_so._sach_ten(b"a\nb") == chan_so._sach_ten(str(b"a\nb")))
check("list str() roi sach", chan_so._sach_ten(["a\nb"]) == chan_so._sach_ten(str(["a\nb"])))
for w in ["​‍", "﻿", "‮‪‬", "   ", "\n\t\r"]:
    ddw = chan_so._dong_mau(_nd_xep([[w, 80.0]], [["L1", 50.0]]), "vi")
    check("vo hinh %r: bo dong, khong ()" % w, ddw == [] or all("()" not in d for d in ddw))

# ---- lop 3: _ten tra ten DA sach ----
import inspect  # noqa: E402
from app.planner import chi_so as _cs  # noqa: E402
check("chu ky _ten", list(inspect.signature(chan_so._ten).parameters) == ["t", "lang"])
check("chu ky _sach_ten", list(inspect.signature(chan_so._sach_ten).parameters) == ["v"])
cu = dict(_cs.SO.get("plan_attainment") or {})
try:
    _cs.SO["plan_attainment"] = dict(cu, ten_vi="D", ten_en="n")
    _cs.SO["plan_attainment"] = dict(cu, ten_vi="FC​01 đạt", ten_en="n")
    check("_ten vi bo ZWSP", chan_so._ten("plan_attainment", "vi") == "FC01 đạt")
    _cs.SO["plan_attainment"] = dict(cu, ten_vi="n", ten_en="A‮B  x")
    check("_ten en bo RLO", chan_so._ten("plan_attainment", "en") == "AB x")
    _cs.SO["plan_attainment"] = dict(cu, ten_vi="A" * 39 + " " + "B" * 10, ten_en="n")
    check("_ten cat 40 khong cach cuoi", chan_so._ten("plan_attainment", "vi") == "A" * 39)
    _cs.SO["plan_attainment"] = dict(cu, ten_vi="​‍﻿", ten_en="n")
    check("_ten Cf rong -> None", chan_so._ten("plan_attainment", "vi") is None)
finally:
    _cs.SO["plan_attainment"] = cu
for lg in ("vi", "en", "ko", None):
    check("_ten la %r -> None" % (lg,), chan_so._ten("khong_co_xyz_123", lg) is None)

# ---- ten binh thuong y het ----
rnd = random.Random(20261019)
ALPHA = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789ĐđÊêÔôƠơƯư가나다라마바사"


def _ten_le():
    while True:
        s = "".join(rnd.choice(ALPHA + "-") for _ in range(rnd.randint(1, 40)))
        if s.strip() and "  " not in s:
            return s


ok_cnt = sum(1 for _ in range(300) if chan_so._sach_ten(nm := _ten_le()) == nm == _sach_cu(nm))
check("300 ten thuong: _sach_ten y het cu", ok_cnt == 300)
ten_moi = chan_so._ten
sach_moi = chan_so._sach_ten
try:
    def _ten_cu(t, lang):
        m = _cs.SO.get(t) or {}
        if lang == "ko":
            return chan_so._TEN_KO.get(t)
        v = m.get("ten_vi" if lang == "vi" else "ten_en")
        return v if isinstance(v, str) and v.strip() else None

    same = 0
    for _ in range(200):
        cao = [(_ten_le(), rnd.uniform(0, 100)) for _ in range(rnd.randint(1, 3))]
        thap = [(_ten_le(), rnd.uniform(0, 100)) for _ in range(rnd.randint(1, 3))]
        cs = rnd.choice(["plan_attainment", "defect", "oee", "yield"])
        ndx = _nd_xep(cao, thap, cs)
        lang = rnd.choice(["vi", "en", "ko"])
        chan_so._sach_ten = _sach_cu
        chan_so._ten = _ten_cu
        a = chan_so._dong_mau(copy.deepcopy(ndx), lang)
        chan_so._sach_ten = sach_moi
        chan_so._ten = ten_moi
        b = chan_so._dong_mau(copy.deepcopy(ndx), lang)
        if a == b:
            same += 1
    check("200 nd thuong: _dong_mau cu/moi y het (%d/200)" % same, same == 200)
finally:
    chan_so._sach_ten = sach_moi
    chan_so._ten = ten_moi

# ---- cau_mau 3 ngon ngu: moi dong 1 dong that ----
for lg in ("vi", "en", "ko"):
    nd0 = nhan_dinh.nhan_dinh(copy.deepcopy(BANG), "production", ("2026-10-01", "2026-10-15"),
                              {"factory": "TMS", "from": "2026-10-01", "to": "2026-10-15"}, "TMS")
    ns = _nguon(nd0)
    cau, loai = chan_so.cau_mau(ns, "san luong", lg, True)
    check("cau_mau %s: loai cau_mau" % lg, loai == "cau_mau")
    for d in chan_so._dong_mau(nd0, lg):
        check("cau_mau %s: 1 dong that" % lg, "\n" not in d and "\r" not in d)
        check("cau_mau %s: khong Cf/Cs" % lg,
              all(unicodedata.category(c) not in ("Cf", "Cs") for c in d))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", len(fails), total[0]))
sys.exit(1 if fails else 0)

