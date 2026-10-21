# -*- coding: utf-8 -*-
"""B84b v2 tester (S1t) — nguong gia dinh: "da dat" khong dau = ket qua, khong bao gio luu so ket qua. Ca pha theo lop:
khoang trang la (tab/NBSP/ZWSP), HOA, nua dau, "da dat duoc", chua dat..., lenh khong dau van luu, en/ko, ReDoS.
0 Groq / MES / DB. Chay: python tests/test_b84b_v2_tester.py (tu Backend)."""
import io
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import logging  # noqa: E402

logging.disable(logging.CRITICAL)
from app.ai import nguong_gia_dinh as NG  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:200])


def so_luu(c):
    r = NG.phan_tich(c)
    if not r or r.get("loai") != "dat":
        return []
    return [m.get("gia_tri") for m in r.get("muc") or []]


def khong90(c):
    check("khong luu 90: %r" % c, 90.0 not in so_luu(c), NG.phan_tich(c))


SEPS = [" ", "  ", "\t", chr(0xa0), " " + chr(0x200b) + " ", chr(0x3000), "\n"]  # ZWSP tron khong khoang trang = "dadat" (khong xet)
for sp in SEPS:
    for pre in ["line 2 ", "Line 2 ", ""]:
        khong90(pre + "da" + sp + "dat OEE 90% sau do tang target OEE len 95%")
        khong90(pre + "da" + sp + "dat OEE 90% sau đó tăng target OEE lên 95%")
        khong90(pre + "da" + sp + "dat target OEE 90%")
for c in ["DA DAT OEE 90% sau do tang target OEE len 95%", "Da Dat target OEE 90%", "LINE 2 DA DAT TARGET OEE 90%",
          "da dat duoc 90% OEE", "line 2 da dat duoc OEE 90% roi tang target OEE len 95%",
          "chua dat 90%, dat target 95%", "line 2 chua dat OEE 90% nen tang target OEE len 95%",
          "da dat target OEE 90 %", "da dat target OEE 90 phan tram"]:
    khong90(c)
# nua dau: "đa dat" / "da đat" khong ro -> khong luu 90 la OK, luu 90 la sai chi khi cau ket qua
for c in ["đa dat OEE 90% sau đó tăng target OEE lên 95%", "da đat OEE 90% sau đó tăng target OEE lên 95%"]:
    khong90(c)
# lenh that van luu 90
for c in ["dat target OEE 90% cho line 2", "line 2 dat target OEE 90%", "dat lai target OEE 90%",
          "đặt target OEE 90% cho line 2", "line 2 đặt target OEE 90%", "Đặt lại target OEE 90% cho line 2",
          "set target OEE 90% for line 2", "line 2 OEE target 90% 로 설정해줘"]:
    check("van luu 90: %r" % c, 90.0 in so_luu(c), NG.phan_tich(c))
# lenh that sau ket qua khong dau: luu 95 hoac khong luu
for c in ["chua dat 90%, dat target 95%", "da dat OEE 90% sau do dat target OEE 95%"]:
    check("95 hoac rong: %r" % c, so_luu(c) in ([], [95.0]), NG.phan_tich(c))
# en / ko khong doi
for c in ["we already achieved 90% OEE then raise the target to 95%", "OEE 90% 달성했고 목표를 95%로 올려줘"]:
    check("en/ko khong luu 90: %r" % c, 90.0 not in so_luu(c), NG.phan_tich(c))
# ReDoS
for c in ["da dat " + "1 " * 10000, "da" + " " * 20000 + "dat 9", "da dat " + "tang 1 " * 3000, "da dat 9 " + "a" * 20000 + " dat 9",
          "da​" * 10000 + "dat 9"]:
    t = time.time()
    NG.phan_tich(c)
    d = time.time() - t
    check("ReDoS %.2fs" % d, d < 1.0, d)
for c in ["", None, 0, "da dat", "da dat 90"]:
    try:
        NG.phan_tich(c)
        check("khong no", True)
    except Exception as e:
        check("khong no %r" % (c,), False, e)
print(("DAT — 0 loi / %d ca" % total) if not fails else ("HONG — %d loi / %d ca" % (fails, total)))
sys.exit(1 if fails else 0)
