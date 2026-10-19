# -*- coding: utf-8 -*-
"""MUSE-C14 — dau_hieu_thoi_gian: bot bao nham "N ca qua <dong tu>", nhan "Last_Week"/"hum wa", don ma chet.

Lop 1 ("qua" nghia "di qua", BLACKLIST hep _QUA_DI_QUA 9 muc <= 15): mac dinh "N don vi qua"
VAN LA KY (nhu cu) de tranh LOT (True -> False = dung ky cu = so sai im lang). Chi False khi ngay
sau "qua" la tu chi viec di qua / qua thiet bi: kiem tra, kiem, may, cong doan, tram, cong, khau,
buoc, lo (co ban khong dau). Ngoai le: "may" + tu hoi de tai nao/gi/hong/dung van True
("3 ngay qua may nao hong"); chi "qua may <ten/ma>" ("5 ngay qua may ep") moi False.
"truoc"/"trc" giu nhu cu ("3 ngay truoc kiem tra" van True). "tuan/thang/nam/quy/may ... qua"
cung giu nhu cu nhung van chan blacklist de "3 tuan qua cong doan han" False.
Lop 2 ("_"): "_" la dau noi trong cum en ("Last_Week"); ranh gioi ngoai
van loai "line_A3"/"ma_last"/"lastname"/"last_known_good".
Lop 3 ("wa"): "wa" = "qua" viet tat, chi tinh theo cap dau "hom/hum/bua" x duoi
"qua/wa/nay" ("hum wa", "hom wa", "bua wa", "hum nay"); "wa" dung mot minh khong tinh.
Don ma chet: _TOI_DA va dinh nghia _ghep thu nhat (tra list) da duoc xoa.

Chay:  python tests/test_b69_c14_muse.py   (tu thu muc Backend). Chi stdlib + app.
"""
import io
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner.dau_hieu_thoi_gian import co_tu_chi_ky  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# (cau, ky vong): moi dong mot ca (de-bai bat buoc + phu them)
CASES = [
    # ---- Lop 1 False: "qua" + tu di qua / qua thiet bi (blacklist _QUA_DI_QUA) ----
    ("sản lượng 2 ca qua kiểm tra", False),
    ("5 ngày qua máy ép", False),
    ("3 tuần qua công đoạn hàn", False),
    ("2 ca qua kiem tra", False),
    ("2 ca qua trạm kiểm", False),
    ("3 ngày qua máy", False),
    ("3 ngày qua kiểm", False),
    ("2 tuần qua công đoạn", False),
    ("3 ngày qua kiểm tra chất lượng", False),
    ("3 ngày qua cổng", False),
    ("2 ca qua khâu hàn", False),
    ("3 ngày qua lò", False),
    ("3 ngày qua bước", False),
    # ---- Lop 1 True: het cau / dau cau / tu duoi cau ----
    ("2 ca qua", True),
    ("3 ngày qua?", True),
    ("3 ngày qua thì sao", True),
    ("5 tuần qua line A", True),
    ("2 ca qua, lỗi nhiều nhất", True),
    ("3 ngày trước kiểm tra", True),
    ("3 ngày qua sản lượng thế nào", True),
    ("3 ngày qua sản lượng", True),
    ("2 ca qua lỗi nhiều nhất", True),
    ("3 ngày qua có vấn đề gì", True),
    ("2 ca qua.", True),
    ("2 ca qua: lỗi nhiều", True),
    ("mười ngày qua", True),
    ("hai tuan qua", True),
    ("tuần qua", True),
    ("mấy ngày qua", True),
    ("tuần qua line A", True),
    ("3 ngày qua OEE thế nào", True),
    ("2 ca qua NG nhiều", True),
    ("3 ngày qua kế hoạch ra sao", True),
    ("3 ngày qua năng suất ra sao", True),
    ("3 ngày qua doanh thu", True),
    ("7 ngày qua hiệu suất", True),
    ("3 ngày qua downtime", True),
    ("3 ngày qua dừng máy bao nhiêu", True),
    ("3 ngày qua tồn kho", True),
    ("3 ngày qua kết quả", True),
    ("3 ngày qua tình hình", True),
    ("3 ngày qua báo cáo", True),
    ("3 ngày qua nhà máy TMS", True),
    ("3 ngày qua FAC01", True),
    ("3 ngày qua máy nào hỏng", True),
    ("3 ngày qua cho tôi xem", True),
    ("3 ngày qua sản xuất thế nào", True),
    ("tuần qua năng suất", True),
    ("tháng qua doanh thu", True),
    ("mấy ngày qua sản xuất thế nào", True),
    ("2 ca qua。", True),
    ("2 ca qua）", True),
    ("hum_wa", True),
    ("hôm_qua", True),
    # ---- Lop 2 True: "_" la dau noi ----
    ("Last_Week", True),
    ("LAST_MONTH oee", True),
    ("this_week", True),
    ("previous_quarter", True),
    ("prev_3_days", True),
    ("last_week output", True),
    ("prev_week", True),
    ("this__week", True),
    # ---- Lop 2 False: ranh gioi van phai co ----
    ("line_A3", False),
    ("ma_last", False),
    ("lastname", False),
    ("last_known_good", False),
    ("lastweek1", False),
    ("XLASTWEEK", False),
    # ---- Lop 3 True: dau hom/hum/bua x duoi qua/wa/nay ----
    ("hum wa", True),
    ("hôm wa", True),
    ("bữa wa", True),
    ("hum nay", True),
    ("HUM WA line A", True),
    ("hum wa line A", True),
    ("bữa wa sản lượng", True),
    ("hom wa", True),
    ("bua wa", True),
    ("hum qua", True),
    # ---- Lop 3 False: "wa" dung mot minh / dinh lien tu khac ----
    ("wa", False),
    ("wafer", False),
    ("kiwa", False),
    ("wa line A", False),
    ("kawa sản lượng", False),
    # ---- Khong lui: cau tran / kieu la ----
    ("3 tháng", False),
    ("wa", False),
]

for s, exp in CASES:
    check("C14 %r -> %s" % (s, exp), co_tu_chi_ky(s) is exp)
    if isinstance(s, str) and s:
        check("C14 NBSP+HOA %r -> %s" % (s, exp),
              co_tu_chi_ky(s.upper().replace(" ", "\xa0", 1)) is exp)

# Cau dai 100k ky tu toan "qua " / "_" / "hum " -> < 0,5 s (ReDoS)
for s in ("qua " * 25000, "_" * 100000, "hum " * 25000):
    t0 = time.monotonic()
    co_tu_chi_ky(s)
    check("C14 ReDoS %r < 0,5 s" % s[:6], time.monotonic() - t0 < 0.5)

# Dau vao None, "", so, bytes -> False, khong vang
for s in (None, 5, b"hqua", "", "   "):
    try:
        check("C14 kieu la %r -> False" % (s,), co_tu_chi_ky(s) is False)
    except Exception as e:  # noqa: BLE001
        check("C14 kieu la %r khong vang (%s)" % (s, e), False)

print("test_b69_c14_muse: %d ca, %d sai" % (total, fails))
print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
