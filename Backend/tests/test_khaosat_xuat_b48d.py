# -*- coding: utf-8 -*-
"""B48d — Khaosat/bao_cao.py ten_file: ten rut gon khong ghi de nhau,
round_id True/1/1.0/'1' khong bi gop.

Chay: python tests/test_khaosat_xuat_b48d.py (tu thu muc Backend).
Khong Docker, khong mang, khong doc YAML/doc. Ky vong lay tu de B48d,
khong sao lai bang hay regex cua san pham (chi regex dinh dang ten file).
"""
import os
import re
import sys

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(BACKEND)
sys.path.insert(0, ROOT)

from Khaosat import bao_cao as bc  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def _R(i, nm="vong-x"):
    return {"round_id": i, "round_name": nm}


def _rows(ids):
    return [_R(i) for i in ids]


def _gio_vn(s):
    return re.fullmatch(r"nhieu-vong-\d{8}-\d{4}\.md", s) is not None


def _an_toan(s):
    return isinstance(s, str) and s.endswith(".md") and "/" not in s and "\\" not in s


# (a) Hai tap khac nhau, cung min/max/n, deu rut gon (> 5 vong) -> ten khac nhau.
_a = bc.ten_file(_rows([1, 2, 3, 4, 5, 7]))
_b = bc.ten_file(_rows([1, 2, 3, 4, 6, 7]))
check("B48d (a): tap [1..5,7] vs [1..5,6,7] cung min/max/n nhung ten khac (%s vs %s)" % (_a, _b),
      _a != _b)
check("B48d (a): ten rut gon mang hash 6 hex (%s)" % _a,
      re.fullmatch(r"nhieu-vong-1-den-7-6vong-[0-9a-f]{6}\.md", _a) is not None)
check("B48d (a): ten rut gon mang hash 6 hex (%s)" % _b,
      re.fullmatch(r"nhieu-vong-1-den-7-6vong-[0-9a-f]{6}\.md", _b) is not None)
_c = bc.ten_file(_rows([1, 2, 3, 4, 5, 9]))
_d = bc.ten_file(_rows([1, 2, 3, 4, 6, 9]))
check("B48d (a): cap thu hai cung min/max/n cung khac ten (%s vs %s)" % (_c, _d), _c != _d)
# Cung tap, thu tu khac + lap id -> cung ten (on dinh, khong phu thuoc thu tu nhap).
check("B48d (a): cung tap, xao tron + lap -> cung ten (%s)" % _a,
      bc.ten_file(_rows([7, 5, 1, 3, 2, 4, 7, 1])) == _a)
check("B48d (a): ten rut gon <= 100 byte, an toan", _an_toan(_a) and len(_a.encode()) <= 100)
# Rut gon vi liet ke > 100 byte, tap co khoang trong -> cung mang hash, <= 100 byte.
_h = bc.ten_file(_rows([10 ** 20, 10 ** 20 + 1, 10 ** 20 + 2, 10 ** 20 + 5]))
check("B48d (a): id lon, liet ke > 100 byte -> rut gon co hash, <= 100 byte (%s)" % _h,
      re.fullmatch(r"nhieu-vong-%d-den-%d-4vong-[0-9a-f]{6}\.md" % (10 ** 20, 10 ** 20 + 5), _h) is not None
      and len(_h.encode()) <= 100)
# Tap lien tuc: min/max/n da xac dinh duy nhat tap -> khong the trung, giu nguyen byte cu.
check("B48d (a): tap lien tuc 1..6 giu nguyen ten cu",
      bc.ten_file(_rows(range(1, 7))) == "nhieu-vong-1-den-6-6vong.md")
check("B48d (a): tap lien tuc id lon giu nguyen ten cu",
      bc.ten_file(_rows([10 ** 20 + j for j in range(4)])) == "nhieu-vong-%d-den-%d-4vong.md" % (10 ** 20, 10 ** 20 + 3))

# (b) True + 1 khong gop: co bool -> nhanh id la (gio VN), khong phai ten 1 vong / liet ke int.
_t = bc.ten_file([_R(True, "vong-true"), _R(1, "vong-1")])
check("B48d (b): True + 1 -> gio VN, khong gop thanh 1 vong (%s)" % _t,
      _gio_vn(_t) and _t not in ("vong-true.md", "vong-1.md"))
_t = bc.ten_file(_rows([True, 1, 2]))
check("B48d (b): True + 1 + 2 -> gio VN, khong phai nhieu-vong-1-2.md (%s)" % _t, _gio_vn(_t))
# (c) 1 va 1.0 khong gop: co float -> nhanh id la.
_t = bc.ten_file(_rows([1, 1.0, 2]))
check("B48d (c): 1 + 1.0 + 2 -> gio VN, khong phai nhieu-vong-1-2.md (%s)" % _t, _gio_vn(_t))
_t = bc.ten_file(_rows([1.0, 2]))
check("B48d (c): 1.0 + 2 -> gio VN (%s)" % _t, _gio_vn(_t))
# (c) 1 va '1' khong gop: co chuoi -> nhanh id la (khoa cu da khac, khoa giu de khong hoi quy).
_t = bc.ten_file(_rows([1, "1", 2]))
check("B48d (c): 1 + '1' + 2 -> gio VN (%s)" % _t, _gio_vn(_t))
# Bool don le / float don le van khong thanh int that (nhanh 1 vong, ten khong-ro neu ten khong khop).
check("B48d: True don le + ten la -> vong-khong-ro.md",
      bc.ten_file([_R(True, "Vong X")]) == "vong-khong-ro.md")
check("B48d: 1.0 don le + ten la -> vong-khong-ro.md",
      bc.ten_file([_R(1.0, "Vong X")]) == "vong-khong-ro.md")

# (d) Duong khong rut gon (<= 5 vong, liet ke <= 100 byte) KHONG doi, tung byte.
check("B48d (d): 5 id -> liet ke", bc.ten_file(_rows(range(1, 6))) == "nhieu-vong-1-2-3-4-5.md")
check("B48d (d): 2 id -> liet ke", bc.ten_file(_rows([2, 9])) == "nhieu-vong-2-9.md")
check("B48d (d): id trung + id khac -> moi id mot lan", bc.ten_file(_rows([3, 3, 2])) == "nhieu-vong-2-3.md")
check("B48d (d): 1 vong lap -> ten vong", bc.ten_file([_R(5, "vong-5")] * 10) == "vong-5.md")
check("B48d (d): ten theo round_name", bc.ten_file([_R(2, "vong-2")]) == "vong-2.md")
check("B48d (d): rows rong -> vong-rong.md", bc.ten_file([]) == "vong-rong.md")

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
