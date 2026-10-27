# -*- coding: utf-8 -*-
"""B84b tester (S3) — nguong gia dinh, cau ghep KHONG DAU "X da dat <so> ... <dong tu lenh> ... <so>": so KET QUA khong
bao gio duoc luu. Luoi chu the x tu noi x dong tu lenh (khong dau VA co dau — cau tron dau) x hoa / ZWSP / toan kho;
cau don "da dat target OEE 90%" (khong dau: da dat = da dat duoc hoac da dat truoc do — khong phai lenh); lenh that
van luu; dau phay / cua so dai -> khong luu so ket qua; ReDoS. 0 Groq / MES / DB. Chay: python tests/test_b84b_tester.py
(tu Backend)."""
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


def khong_luu_ket_qua(c, kq=90.0):
    check("khong luu so ket qua %s: %r" % (kq, c), kq not in so_luu(c), NG.phan_tich(c))


CHU = ("line 2", "Line HE01", "TMS", "ca 1 hom qua", "may M5")
NOI = ("sau do", "xong", "roi", "thi", "nen", "va", "so", "then", "", "nhung")
LENH_KD = ("dat target OEE 95%", "chot target OEE 95%", "tang target OEE len 95%", "nang target OEE 95%",
           "set target OEE 95%", "doi target OEE thanh 95%", "chinh target OEE 95%")
LENH_CD = ("đặt target OEE 95%", "chốt target OEE 95%", "tăng target OEE lên 95%", "nâng target OEE 95%",
           "đổi target OEE thành 95%", "chỉnh target OEE 95%", "hãy đặt target OEE 95%")

# 1. khong dau ca cau: luoi chu the x tu noi x dong tu lenh
for chu in CHU:
    for noi in NOI:
        for lenh in LENH_KD:
            khong_luu_ket_qua("%s da dat OEE 90%% %s %s" % (chu, noi, lenh))
# 2. CAU TRON DAU: menh ket qua khong dau, menh lenh co dau (cung lop "da dat <so> + dong tu lenh")
for chu in CHU:
    for lenh in LENH_CD:
        khong_luu_ket_qua("%s da dat OEE 90%% sau đó %s" % (chu, lenh))
# 3. bien the go: hoa, ZWSP, toan kho, khoang trang thua
for c in ("LINE 2 DA DAT OEE 90% SAU DO DAT TARGET 95%", "line 2 da\u200b dat OEE 90% roi dat target 95%",
          "line 2 da dat OEE \uff19\uff10% roi dat target 95%", "line 2  da   dat  OEE 90%   xong   chot target 95%",
          "Line 2 Da Dat OEE 90% Xong Chot Target 95%"):
    khong_luu_ket_qua(c)
# 4. cau don khong dau "da dat target OEE 90%" (da dat duoc / da dat truoc do) -> khong phai lenh moi
for c in ("da dat target OEE 90%", "line 2 da dat target OEE 90%", "TMS da dat muc tieu OEE 90%", "da dat nguong OEE 90%"):
    khong_luu_ket_qua(c)
# 5. ngan bang dau phay / cua so dai: KHONG luu so ket qua (hoi lai hoac luu 95 deu duoc)
for c in ("line 2 da dat OEE 90%, dat target OEE 95%", "line 2 da dat OEE 90%; chot target OEE 95%",
          "line 2 da dat OEE 90% trong ca sang hom qua theo bao cao cua quan ly san xuat xuong so mot nen dat target OEE 95%"):
    khong_luu_ket_qua(c)
# 6. lenh that van luu dung so
for c, ky in (("dat target OEE 95%", [95.0]), ("đặt target OEE 95%", [95.0]), ("set OEE target 95%", [95.0]),
              ("target OEE 95%", [95.0]), ("chot target OEE 95%", [95.0])):
    check("lenh that %r luu %s" % (c, ky), so_luu(c) == ky, NG.phan_tich(c))
# 7. co dau ca cau (B84 s2) khong doi: chi luu phan lenh hoac khong luu, khong bao gio 90
for c in ("line 2 đã đạt OEE 90% sau đó đặt target 95%", "line 2 đã đạt OEE 90% xong chốt target 95%",
          "line 2 đã đạt OEE 90%, đặt target OEE 95%"):
    khong_luu_ket_qua(c)
# 8. ReDoS
for s in ("da dat " * 3000 + "1", "da dat 1 " + "x" * 20000 + " dat 2", "da dat 9" + " 9" * 5000 + " dat 9" * 2000):
    t0 = time.process_time()
    NG.phan_tich(s[:NG.CAU_TOI_DA])
    NG._MO_HO_KHONG_DAU_RE.search(s)
    check("ReDoS %r < 1s" % s[:12], time.process_time() - t0 < 1.0, time.process_time() - t0)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
