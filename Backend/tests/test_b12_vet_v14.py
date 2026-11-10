# -*- coding: utf-8 -*-
"""B12-VET-V14 (GS E131) — sua tang 1: _is_generic_object dung ham chuan hoa
cua mo_hinh_mien (ten_chuan) thay vi pipeline tu dung trong hieu_cau.py.

Ky vong viet tu luat noi bang loi (de bai + GS E118): mot cum doi tuong la
CHUNG (khong ten rieng) khi moi token cua no la ten loai cua chinh loai do
(ten loai vi/en/ko trong mo_hinh_mien, qua doi_tuong_loai) hoac tu chi dinh /
tu dem (config) hoac so tran, va co it nhat mot token ten loai. Token khac
(ten rieng, ma, tu noi dung khac) -> khong chung.

Bang ky vong duoi day CHINH LA ket qua do tren GOC efd9305a truoc khi sua
(bang doi chung truoc/sau theo de): sau sua phai GIONG HET.

Them hai khoa cua luat E131: hieu_cau.py khong con tu chuan hoa Unicode /
ha chu (chuoi cam lay tu ten luat cua test_mhm_p1_v4), va _fold_word lay
tu ten_chuan cua mo_hinh_mien.

Chay: python tests/test_b12_vet_v14.py (tu Backend). Xanh ca tren goc lan
sau sua o phan hanh vi (tren goc do 2 ca khoa nguon E131).
"""
import io
import os
import sys
import unicodedata

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import hieu_cau as hc  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


# --- 1. Doi chung _is_generic_object: (loai, nguyen_van) -> chung? ------------
# True = chi gom ten loai + tu chi dinh/dem + so; False = co ten rieng / ma /
# tu noi dung, hoac thieu ten loai, hoac loai khong hop le.
CASES = [
    ("may", "máy này", True), ("may", "máy đó", True), ("may", "một máy", True),
    ("may", "thiết bị này", True), ("may", "MÁY NÀY", True), ("may", "May Nay", True),
    ("may", "this machine", True), ("may", "that equipment", True),
    ("may", "the machine", True), ("may", "이 설비", True), ("may", "그 장비", True),
    ("may", "máy 1", True), ("may", "1 máy", True),
    ("may", "máy MD-2201", False), ("may", "máy sấy", False),
    ("may", "this machine MD-2201", False),
    ("tram", "trạm này", True), ("tram", "trạm đó", True),
    ("tram", "this station", True), ("tram", "이 작업장", True),
    ("tram", "trạm final", False), ("tram", "TRẠM NÀY", True),
    ("line", "line này", True), ("line", "dây chuyền này", True),
    ("line", "this line", True), ("line", "이 라인", True),
    ("line", "line CA01", False), ("line", "line 2", True),
    ("ca", "ca này", True), ("ca", "ca 1", True), ("ca", "this shift", True),
    ("ca", "ca đêm", False),
    ("kho", "kho này", True), ("kho", "kho thành phẩm", False),
    ("may", "", False), ("may", "này", False),
    ("", "máy này", False), ("xyz", "máy này", False),
    # Cung mot cum, chi khac dang Unicode tach dau (NFD): van la cum chung.
    ("may", unicodedata.normalize("NFD", "máy này"), True),
    ("tram", unicodedata.normalize("NFD", "trạm đó"), True),
]
for loai, nv, want in CASES:
    got = hc._is_generic_object({"loai": loai, "nguyen_van": nv})
    check("generic [%s | %s]" % (loai, nv), got == want, got)

# --- 2. _fold_word: giong luat gap (chu thuong, bo dau, gop khoang trang) ----
FOLDS = [
    ("MÁY NÀY", "may nay"), ("Thiết Bị", "thiet bi"), ("dây chuyền", "day chuyen"),
    ("Workstation", "workstation"), ("이 설비", "이 설비"), ("스테이션", "스테이션"),
    ("  MỘT   Máy  ", "mot may"), ("TRẠM", "tram"),
]
for raw, want in FOLDS:
    check("fold_word [%s]" % raw, hc._fold_word(raw) == want, hc._fold_word(raw))
check("fold_enum giu dang khoa enum", hc._fold_enum("Ngày") == "ngay" and hc._fold_enum("TUẦN") == "tuan",
      (hc._fold_enum("Ngày"), hc._fold_enum("TUẦN")))
check("fold_enum khong dung chuoi thi tra nguyen", hc._fold_enum(5) == 5 and hc._fold_enum(None) is None)
check("_chuan ha chu, giu dau", hc._chuan("Sản Lượng") == "sản lượng", hc._chuan("Sản Lượng"))
check("_bo_dau bo dau, giu khoang trang don", hc._bo_dau("sản lượng") == "san luong", hc._bo_dau("sản lượng"))

# --- 3. Khoa nguon E131: chuan hoa chi o mo_hinh_mien --------------------------
SRC = os.path.join(os.path.dirname(__file__), "..", "app", "planner", "hieu_cau.py")
text = open(SRC, encoding="utf-8").read()
check("hieu_cau khong tu goi chuan hoa Unicode", "unicodedata.normalize" not in text)
check("hieu_cau khong tu ha chu kieu casefold", ".casefold()" not in text)
check("hieu_cau lay ten_chuan tu mo_hinh_mien", "from app.dw.mo_hinh_mien import ten_chuan" in text)

print("B12_VET_V14: %d/%d ca dung" % (total - fails, total))
if fails:
    print("HONG — %d loi / %d ca" % (fails, total))
    sys.exit(1)
print("DAT — 0 loi / %d ca" % total)
