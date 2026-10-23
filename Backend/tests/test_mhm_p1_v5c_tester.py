# -*- coding: utf-8 -*-
"""MHM-P1 vong 5c — sun-tester (23/10). ten_chuan: bo vo hinh -> NFKC -> casefold -> NFKC -> gop trang.
  1. Luy dang tren chuoi NHIEU ky tu (seed co dinh): dau ket hop, Cf, chu hoa dac biet, jamo, full-width.
  2. Ky tu casefold-khong-dong-voi-NFKC (U+01F0, U+0390, U+1E96...) o dau/giua/cuoi ten.
  3. Bat bien: chen Cf tai MOI vi tri khong doi ket qua; NFC==NFD; hoa==thuong; ket qua khong chua Cf/khoang trang kep.
  4. nap_b: ten trung chi khac casefold-open / Cf -> MoHinhMienLoi.
  5. Dot bien: bo NFKC sau casefold; NFKC truoc translate; bo translate -> do.
Moi file ghi vao mkdtemp cua chinh test."""
import copy
import os
import random
import sys
import tempfile
import unicodedata

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
from app.dw import mo_hinh_mien as mhm  # noqa: E402

fails = 0
total = 0


def check(name, cond, chi_tiet=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, chi_tiet)


tmp = tempfile.mkdtemp(prefix="mhm_v5c_")
VB = open(mhm.DUONG_B, encoding="utf-8").read()
B0 = yaml.safe_load(VB)
t = mhm.ten_chuan
U = unicodedata
NFC = lambda s: U.normalize("NFC", s)  # noqa: E731
NFD = lambda s: U.normalize("NFD", s)  # noqa: E731
hx = lambda s: [hex(ord(c)) for c in s]  # noqa: E731

# ky tu casefold khong dong voi NFKC (tu tim, khong chep tu coder)
MO = [chr(c) for c in range(0x110000) if not 0xD800 <= c < 0xE000
      and U.normalize("NFKC", U.normalize("NFKC", chr(c)).casefold()) != U.normalize("NFKC", chr(c)).casefold()]
print("INFO ky tu casefold-khong-dong:", len(MO), [hex(ord(c)) for c in MO[:8]])
check("co ky tu casefold-khong-dong (de lam bai thu co y nghia)", len(MO) >= 10, len(MO))
CF = [chr(c) for c in (0x200B, 0x200C, 0x200D, 0xFEFF, 0xAD, 0x2060, 0x200E, 0x202A, 0x2066, 0x61C, 0x34F)]
POOL = (["a", "e", "o", "A", "E", "ß", "ẞ", "İ", "ǅ", "ﬁ", "ﬃ", "ｗ", "Ｗ", "ς", "Σ", "ᾳ", "ǰ", "ΐ", "ẖ", "ŉ", "ÿ", "Ǆ", " ", " ", "　", "\t", "-", "x"]
        + [chr(0x300), chr(0x301), chr(0x302), chr(0x323), chr(0x345), chr(0x309), chr(0x31b)]
        + ["ᄒ", "ᅡ", "ᆫ", "ㅎ", "한", "플", "ｱ", "ﾞ", "ệ", "ố", "Ổ", "đ", "Đ"]
        + CF + MO[:12])
rng = random.Random(20261023)
mau = ["".join(rng.choice(POOL) for _ in range(rng.randint(1, 8))) for _ in range(6000)]
bad = [x for x in mau if t(t(x)) != t(x)]
check("luy dang tren 6000 chuoi ngau nhien 1-8 ky tu (seed 20261023)", not bad, [hx(b) for b in bad[:3]])
bad = [x for x in mau if t(NFC(x)) != t(NFD(x))]
check("NFC == NFD tren 6000 chuoi ngau nhien", not bad, [hx(b) for b in bad[:3]])
# chen Cf o moi vi tri
bad = []
for x in mau[:1500]:
    base = t(x)
    for i in range(len(x) + 1):
        y = x[:i] + rng.choice(CF) + x[i:]
        if t(y) != base:
            bad.append((hx(x), i))
            break
check("chen Cf tai moi vi tri khong doi ket qua (1500 chuoi)", not bad, bad[:3])
bad = [x for x in mau if any(U.category(c) == "Cf" for c in t(x))]
check("ket qua khong con Cf", not bad, [hx(b) for b in bad[:3]])
bad = [x for x in mau if "  " in t(x) or t(x) != t(x).strip() or any(c.isspace() and c != " " for c in t(x))]
check("ket qua khong chua khoang trang kep / bien / khoang trang la", not bad, [hx(b) for b in bad[:3]])
bad = [x for x in mau if t(x.upper()) != t(x.lower())]
print("INFO hoa!=thuong tren mau (chi ghi nhan, upper/lower khong dong voi casefold voi vai ky tu):", len(bad))
bad = [x for x in mau if t(x) != t(t(t(x)))]
check("luy dang bac 3", not bad)
# sweep 2 ky tu: moi code point x (a, U+0301, Cf-mau)
bad = []
for c in range(0x110000):
    if 0xD800 <= c < 0xE000:
        continue
    for x in ("a" + chr(c) + "́", chr(c) + "́"):
        if t(t(x)) != t(x):
            bad.append(hx(x))
check("quet moi code point: luy dang voi dau ket hop", not bad, bad[:4])
# 2. ky tu casefold-khong-dong o dau/giua/cuoi
for ch in MO[:40]:
    ok = all(t(t(x)) == t(x) for x in (ch + "ab", "ab" + ch, "a" + ch + "b", "a " + ch + " b"))
    if not ok:
        check("casefold-khong-dong U+%04X o dau/giua/cuoi: luy dang" % ord(ch), False, hx(t("a" + ch + "b")))
check("casefold-khong-dong (40 ky tu x 4 vi tri): luy dang", True)
for ten, a, b in (("U+01F0 ǰ", "ǰ", "ǰ"), ("U+0390 ΐ", "ΐ", "ΐ"), ("U+1E96 ẖ", "ẖ", "ẖ"), ("ǰ hoa J+caron", "J̌", "ǰ"),
                  ("ǰ giua ten", "x ǰ y", "x J̌ y"), ("NFD ΐ", NFD("ΐ"), "ΐ"), ("ẖ + Cf", "ẖ​", "ẖ")):
    check("casefold-open bang nhau [%s]" % ten, t(a) == t(b), (hx(t(a)), hx(t(b))))
# bat bien cu
check("v5b: a ZWSP U+0301 == á", t("a​́") == t("á"))
check("v5b: jamo + ZWSP == 한", t("ᄒ​ᅡᆫ") == t("한"))
check("giu dau: tổ != to; má != ma; 하 != 한", t("tổ") != t("to") and t("má") != t("ma") and t("하") != t("한"))
check("ß == ss; ẞ == ss; ﬁ == fi; ｗ == w", t("ß") == t("ss") == t("ẞ") and t("ﬁ") == t("fi") and t("ｗ") == t("w"))
check("khoang trang: 5 kieu -> mot dau cach", t("a  \t　\nb") == "a b")
# 4. nap_b
for ten, v in (("ǰ vs j+caron", "xǰ"), ("ΐ", "xΐ"), ("ẖ+SHY", "xẖ­")):
    b = copy.deepcopy(B0)
    b["ten_loai"]["plant"]["ten_vi"].append(v)
    b["ten_loai"]["team"]["ten_vi"].append(NFD(v).replace("x", "X") + "​")
    p = os.path.join(tmp, "n.yaml")
    open(p, "w", encoding="utf-8").write(yaml.safe_dump(b, allow_unicode=True))
    try:
        mhm.nap_b(p)
        check("nap_b: ten trung chi khac casefold-open/NFD/Cf [%s] -> loi" % ten, False)
    except mhm.MoHinhMienLoi as e:
        check("nap_b: ten trung [%s] -> MoHinhMienLoi 'trung'" % ten, "trung" in str(e), str(e)[:150])

# 5. dot bien
G = mhm.ten_chuan
BV = mhm._BO_VO_HINH


def dung(f):
    return (all(f(x) == f(f(x)) for x in mau[:3000]) and f("a​́") == f("á") and f("ǰ") == f("J̌")
            and f("ß") == f("ss") and f("a  \tb") == "a b"
            and all(f(NFC(x)) == f(NFD(x)) for x in mau[:3000]))


check("nen: ban that thoa 4 bat bien", dung(G))
D = {
    "bo NFKC sau casefold": lambda x: " ".join(U.normalize("NFKC", x.translate(BV)).casefold().split()),
    "NFKC truoc translate, khong NFKC lai (v5b)": lambda x: " ".join(U.normalize("NFKC", x).translate(BV).casefold().split()),
    "bo translate": lambda x: " ".join(U.normalize("NFKC", U.normalize("NFKC", x).casefold()).split()),
    "casefold -> lower": lambda x: " ".join(U.normalize("NFKC", U.normalize("NFKC", x.translate(BV)).lower()).split()),
    "bo gop trang": lambda x: U.normalize("NFKC", U.normalize("NFKC", x.translate(BV)).casefold()).strip(),
}
for ten, f in D.items():
    check("DOT BIEN [%s] -> bo bat bien do" % ten, not dung(f))
mhm.ten_chuan = G
check("hoan nguyen", dung(mhm.ten_chuan))

import shutil  # noqa: E402
shutil.rmtree(tmp, ignore_errors=True)
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
