# -*- coding: utf-8 -*-
"""Test cham cheo vong 3 cho MUSE-B112 (luong M1, KHONG sua san pham).

Chay: cd Backend && python3 tests/test_rv3_b112.py
Chi goi effective_locale (dau vao -> dau ra), khong quet chuoi ma nguon.
Ky vong khong chep tu bang van hay regex cua san pham, ma tu quy tac de-bai:
  - URL/email/duong dan la token TRUNG TINH: sau khi loai, neu khong con
    tu co nghia thi phai giu locale_truoc, khong duoc lat sang en vi token
    cua chinh URL/ten tep/duong dan.
  - Cau tieng Anh ngan trong ngu canh nha may (buy stock orders, true value
    TMS, unit queue LA01) phai ra en.

Nhom LOI: token trung tinh van rot lai, lam lat locale_truoc.
Nhom KIEM CHUNG: cac ca vong 3 da sua dung, phai giu nguyen (DAT).
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.locale_detect import effective_locale as f

# (cau, giao dien, locale_truoc, mong doi)
LOI_1_TEN_MIEN_TEP_TRAN = [
    ("example.com", "en", "vi", "vi"),
    ("example.com/x", "en", "vi", "vi"),
    ("example.com", "vi", "ko", "ko"),
    ("report.xlsx", "en", "vi", "vi"),
    ("LA01.csv", "en", "vi", "vi"),
    ("show report.xlsx", "en", "vi", "vi"),
    ("xem report.xlsx", "en", "vi", "vi"),
]
LOI_2_DUONG_DAN_GACH_CHEO_VA_GACH_NGUOC = [
    (r"\\server\share", "en", "vi", "vi"),
    ("foo/bar", "en", "vi", "vi"),
    ("orders/foo", "en", "vi", "vi"),
    ("xem foo/bar", "en", "vi", "vi"),
    (r"foo\bar", "en", "vi", "vi"),
]
LOI_3_WWW_VIET_HOA = [
    ("WWW.EXAMPLE.COM/X", "en", "vi", "vi"),
    ("Www.example.com", "en", "vi", "vi"),
]
KIEM_CHUNG = [
    ("https://example.com/x", "en", "vi", "vi"),
    ("www.example.com/x", "en", "vi", "vi"),
    ("xem /tmp/bao_cao.xlsx", "en", "vi", "vi"),
    ("stock orders https://example.com/x", "vi", None, "en"),
    ("buy stock orders", "vi", None, "en"),
    ("true value TMS", "vi", None, "en"),
    ("unit queue LA01", "vi", None, "en"),
]


def main():
    dat = loi = 0
    for ten, nhom in [
        ("LOI1", LOI_1_TEN_MIEN_TEP_TRAN),
        ("LOI2", LOI_2_DUONG_DAN_GACH_CHEO_VA_GACH_NGUOC),
        ("LOI3", LOI_3_WWW_VIET_HOA),
        ("KIEM_CHUNG", KIEM_CHUNG),
    ]:
        for text, gd, truoc, want in nhom:
            got = f(text, gd, truoc)
            if got == want:
                dat += 1
            else:
                loi += 1
                print("SAI %s %r [%s] truoc=%s can %s, nhan %s" % (ten, text, gd, truoc, want, got))
    print("RV3-B112 DAT %d, LOI %d" % (dat, loi))
    return 1 if loi else 0


if __name__ == "__main__":
    sys.exit(main())
