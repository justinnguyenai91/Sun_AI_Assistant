# -*- coding: utf-8 -*-
"""Test cham cheo vong 2 cho MUSE-B112 (luong M1, KHONG sua san pham).

Chay: cd Backend && python3 tests/test_rv2_b112.py
Khong goi mang / DB / Docker / Groq / MES. Chi goi effective_locale
(dau vao -> dau ra), khong quet chuoi ma nguon.

Ky vong: DAT 38, LOI 11 tren code M2 vong 2.
11 ca LOI la 2 loi:
- LOI #1 (8 ca): bang van sinh thieu cac van 'ue' (tri tue, hau due),
  'uyt' (huyt sao, quyt chin), 'uynh' (huynh de), 'ynh' (hoa quynh),
  nen cau vi khong dau 2 tu chua cac van nay bi lat thanh en.
- LOI #2 (3 ca): token cua URL bi tinh la tu tieng Anh, luat en-cut
  no truoc ca khi co locale_truoc, nen URL (ke ca 'xem <URL>') khong
  giu duoc locale_truoc.
"""
import io
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.locale_detect import effective_locale as f  # noqa: E402

# (ten, cau, giao dien, locale_truoc, ky vong)
CASES = [
    # LOI #1: van 'ue' thieu (am dem u + nguyen am e).
    ("M1_ue_tri_tue_en", "tri tue", "en", None, "vi"),
    ("M1_ue_tri_tue_vi", "tri tue", "vi", None, "vi"),
    ("M1_ue_hau_due", "hau due", "en", None, "vi"),
    ("M1_ue_tue_giac", "tue giac", "en", None, "vi"),
    # LOI #1: van 'uyt' thieu (am dem u + y + am cuoi t).
    ("M1_uyt_huyt_sao", "huyt sao", "en", None, "vi"),
    ("M1_uyt_quyt_chin", "quyt chin", "en", None, "vi"),
    # LOI #1: van 'uynh'/'ynh' thieu (y + am cuoi nh, co/khong am dem u).
    ("M1_uynh_huynh_de", "huynh de", "en", None, "vi"),
    ("M1_ynh_hoa_quynh", "hoa quynh", "en", None, "vi"),
    # LOI #2: URL pha giu locale_truoc.
    ("M2_url_truoc_vi", "https://example.com/x", "en", "vi", "vi"),
    ("M2_url_truoc_ko", "https://example.com/x", "vi", "ko", "ko"),
    ("M2_xem_url_truoc_vi", "xem https://example.com/x", "en", "vi", "vi"),
    # Doi chung: cau vi mau trong de (giao dien en van ra vi).
    ("ctrl_vi_ton_kho", "ton kho TMS", "en", None, "vi"),
    ("ctrl_vi_san_luong", "san luong line LA01", "en", None, "vi"),
    ("ctrl_vi_don_hang", "don hang thang 9", "en", None, "vi"),
    ("ctrl_vi_doanh_thu", "doanh thu thang 10", "en", None, "vi"),
    ("ctrl_vi_so_luong", "so luong may CA01", "en", None, "vi"),
    ("ctrl_vi_ton_kho_kho", "ton kho kho A", "en", None, "vi"),
    # Doi chung: cau en mau trong de.
    ("ctrl_en_stock", "stock TMS", "en", None, "en"),
    ("ctrl_en_output", "output line LA01", "en", None, "en"),
    ("ctrl_en_orders", "orders September", "en", None, "en"),
    ("ctrl_en_yield", "yield CA01 today", "en", None, "en"),
    ("ctrl_en_production", "production orders TMS August 2026", "en", None, "en"),
    ("ctrl_en_stock_gd_vi", "stock TMS", "vi", None, "en"),
    # Doi chung: tu en hay gap trong muc 0b khong bi nhiem van.
    ("ctrl_en_status", "status report TMS", "en", None, "en"),
    ("ctrl_en_prod_line", "production line TMS", "en", None, "en"),
    ("ctrl_en_inventory", "inventory balance TMS", "en", None, "en"),
    # Doi chung: ko va tron co dau (theo dac ta).
    ("ctrl_ko_hangul", "오늘 생산량", "vi", None, "ko"),
    ("ctrl_ko_ma", "생산량 LA01", "vi", None, "ko"),
    ("ctrl_ko_tu_en", "production 오늘", "vi", None, "ko"),
    ("ctrl_vi_codau", "sản lượng TMS", "en", None, "vi"),
    ("ctrl_vi_codau_en", "sản lượng and stock TMS", "en", None, "vi"),
    # Doi chung: mo ho giu truoc / khong crash.
    ("ctrl_moho_why", "why?", "en", "en", "en"),
    ("ctrl_moho_ok", "ok?", "vi", "ko", "ko"),
    ("ctrl_chi_ma", "LA01", "en", None, "vi"),
    ("ctrl_rong", "", "en", None, "vi"),
    ("ctrl_khoang_trang", "   ", "en", "ko", "ko"),
    ("ctrl_so_thuan", "12345", "en", None, "vi"),
    ("ctrl_emoji", "\U0001F600\U0001F600", "en", None, "vi"),
    ("ctrl_none", None, "en", None, "vi"),
    # Doi chung: cac ca loi vong 1 nay da het (kiem hoi quy).
    ("ctrl_rv1_day_chuyen", "day chuyen", "en", None, "vi"),
    ("ctrl_rv1_ke_hoach", "ke hoach", "en", None, "vi"),
    ("ctrl_rv1_doanh_thu", "doanh thu", "en", None, "vi"),
    ("ctrl_rv1_hoa_don", "hoa don", "en", None, "vi"),
    ("ctrl_rv1_cua_hang", "cua hang", "en", None, "vi"),
    ("ctrl_rv1_dung_may", "dung may", "en", None, "vi"),
    ("ctrl_rv1_chuyen_line", "chuyen line LA01", "en", None, "vi"),
    ("ctrl_rv1_mua_hang", "mua hang hoa", "en", None, "vi"),
]


def main() -> int:
    dat = loi = 0
    for ten, cau, gd, truoc, want in CASES:
        got = f(cau, gd, truoc)
        if got == want:
            dat += 1
        else:
            loi += 1
            print("SAI  %s: duoc %r, ky vong %r (cau %r, gd %s, truoc %s)"
                  % (ten, got, want, cau, gd, truoc))
    t0 = time.time()
    r1 = f("a" * 100000, "en")
    dt1 = time.time() - t0
    if dt1 < 2.0 and r1 == "vi":
        dat += 1
    else:
        loi += 1
        print("SAI  perf_100k_a: %.3fs -> %r" % (dt1, r1))
    t0 = time.time()
    r2 = f("stock " * 20000, "en")
    dt2 = time.time() - t0
    if dt2 < 2.0 and r2 == "en":
        dat += 1
    else:
        loi += 1
        print("SAI  perf_stock_20k: %.3fs -> %r" % (dt2, r2))
    print("RV2-B112 DAT %d, LOI %d" % (dat, loi))
    return 1 if loi else 0


if __name__ == "__main__":
    sys.exit(main())
