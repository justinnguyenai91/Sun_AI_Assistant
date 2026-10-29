# -*- coding: utf-8 -*-
"""MUSE-R-B112 — TEST DO CUA REVIEWER (khong sua san pham).

Chay: cd Backend && python3 tests/test_rv_b112.py
Chi goi effective_locale (hanh vi dau vao -> dau ra), khong quet chuoi ma nguon.
"""
import os
import sys
import time

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

from app.locale_detect import effective_locale as f

LOI = []
DEM = [0]


def kiem(ten, that, kv):
    DEM[0] += 1
    if that != kv:
        LOI.append("%s: duoc %r, ky vong %r" % (ten, that, kv))


def main():
    # LOI 1 — locale_detect.py:29-35: _VAN thieu van tieng Viet (ua, oa, oanh,
    # oach, uyen, ung, ui, ia, oe...). Cac tu Viet co van thieu bi dem la
    # 'khong tach duoc' (giong tu tieng Anh), nen cau Viet ngan 2-3 tu bi
    # lat thanh en-cut khi so tu khong-tach >= so tu Viet. Ky vong vi vi day
    # la cau tieng Viet ro rang, khong phai cau tieng Anh cut; luat D2 (vi
    # khong dau o giao dien en van la vi) cung doi hoi nhu vay.
    for s in ("day chuyen", "ke hoach", "doanh thu", "hoa don",
              "cua hang", "dung may", "chuyen line LA01", "mua hang hoa"):
        kiem("L1_vi_%s_ui_vi" % s.replace(" ", "_"), f(s, "vi"), "vi")
        kiem("L1_vi_%s_ui_en" % s.replace(" ", "_"), f(s, "en"), "vi")
    # Doi chung (da dung tren code M2, phai tiep tuc xanh sau khi sua LOI 1):
    for s in ("ton kho TMS", "san luong line LA01", "don hang thang 9",
              "doanh thu thang 10", "so luong may CA01", "ton kho kho A",
              "day chuyen san luong", "ke hoach thang 9"):
        kiem("ctrl_vi_%s" % s.replace(" ", "_"), f(s, "vi"), "vi")
    for s in ("stock TMS", "output line LA01", "orders September",
              "yield CA01 today", "production orders TMS August 2026"):
        kiem("ctrl_en_%s" % s.replace(" ", "_"), f(s, "en"), "en")
    kiem("ctrl_ko", f("LA01 생산량", "vi"), "ko")
    kiem("ctrl_ko_tron_en", f("production 오늘", "en"), "ko")
    kiem("ctrl_moho_why_truoc_en", f("why?", "vi", "en"), "en")
    kiem("ctrl_moho_chi_ma", f("LA01", "vi"), "vi")
    t0 = time.time()
    r = f("stock " * 20000, "en")
    dt = time.time() - t0
    kiem("ctrl_hieu_nang", (r, dt < 5.0), ("en", True))
    print("RV-B112 DAT %d, LOI %d" % (DEM[0] - len(LOI), len(LOI)))
    for loi in LOI:
        print("SAI", loi)
    return 1 if LOI else 0


if __name__ == "__main__":
    sys.exit(main())
