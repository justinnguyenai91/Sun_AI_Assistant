# -*- coding: utf-8 -*-
"""Test cham cheo MUSE-R-B112v5b (M1, KHONG sua san pham).

Chay: cd Backend && ../.venv/bin/python tests/test_rv_P1_B112_V5b.py
Chi goi effective_locale va hang chung ktl.MA_NGON_NGU. Ky vong lay tu
de-bai V5b (bo ba ma ngon ngu vi/en/ko) va ngu phap cau that cua nguoi
dung Dongjin, khong chep regex/bang cua san pham. File nay KHONG phai test
bat loi ratchet: loi ratchet (chu cung trong _analyze_chinh) duoc bat boi
tests/test_bai56.py (H1/H8) — xem REVIEW.md muc T1/T4.
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.locale_detect import effective_locale as f  # noqa: E402
from app.ai.khung_tra_loi import MA_NGON_NGU  # noqa: E402

# (cau, locale giao dien, locale truoc, mong doi) — cau that moi, khong co
# trong de-bai V5b hay XONG cua bai bi cham.
CASES = [
    ("xem ton kho line BA01 nha may TMS thang nay", "en", None, "vi"),
    ("cho xem san luong ca dem hom qua o DJVN", "en", None, "vi"),
    ("show production output for line BA01 yesterday", "vi", None, "en"),
    ("check stock level for TMS warehouse today", "vi", None, "en"),
    ("어제 야간 생산량을 보여줘", "vi", None, "ko"),
    ("TMS 공장 재고 현황 알려줘", "vi", None, "ko"),
]


def main():
    dat = loi = 0
    for text, gd, truoc, want in CASES:
        got = f(text, gd, truoc)
        if got == want:
            dat += 1
        else:
            loi += 1
            print("SAI %r [%s] can %s, nhan %s" % (text, gd, want, got))
    # Nguon chung cua ban sua: bo ba ma phai chua dung vi/en/ko va khong
    # chua ma la (fr/ja) — neu hang nay doi, nhanh _analyze_chinh doi theo.
    for ma in ("vi", "en", "ko"):
        if ma in MA_NGON_NGU:
            dat += 1
        else:
            loi += 1
            print("SAI MA_NGON_NGU thieu %r" % ma)
    for ma in ("fr", "ja"):
        if ma not in MA_NGON_NGU:
            dat += 1
        else:
            loi += 1
            print("SAI MA_NGON_NGU thua %r" % ma)
    print("RV-P1-B112-V5b DAT %d, LOI %d" % (dat, loi))
    return 1 if loi else 0


if __name__ == "__main__":
    sys.exit(main())
