# -*- coding: utf-8 -*-
"""MUSE-C14 vong 3 + B69b — ca LOT reviewer tim thay: TRUE phai True (cau co tu chi ky); FALSE la tu khong ky."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app.planner.dau_hieu_thoi_gian import co_tu_chi_ky as f

TRUE = [
    # (1) "tuan/thang/may ngay qua" tra ve nhu goc 1dae49b
    "tuần qua máy ép", "tháng qua máy ép chạy sao", "mấy ngày qua máy ép dừng bao lâu",
    "tuần qua kiểm tra lỗi", "mấy tuần qua công đoạn hàn", "3 tuần qua công đoạn hàn",
    # (2) tu di qua dung cuoi cau / truoc dau cau / khong theo sau ten-ma
    "3 ngày qua máy", "3 ngày qua máy?", "3 ngày qua máy móc", "3 ngày qua máy ra sao",
    "3 ngày qua cổng", "3 ngày qua bước",
    # (3) tu hoi sau moi tu di qua
    "3 ngày qua công đoạn nào lỗi nhiều", "3 ngày qua trạm nào dừng", "3 ngày qua khâu nào chậm",
    "3 ngày qua bước nào lỗi", "3 ngày qua lò hỏng mấy lần",
    # NEN reviewer: kiem ke kho
    "7 ngày qua kiểm kê", "7 ngay qua kiem ke",
    # B69b (S1): bo han luat "qua = di qua" — sau 3 vong van lot cac cau duoi; "N don vi qua <x>" mo ho
    # nen giu True nhu goc 1dae49b (bo sot = so sai im lang, nang hon hoi lai thua)
    "sản lượng 2 ca qua kiểm tra", "5 ngày qua máy ép", "2 ca qua kiem tra",
    "3 ngày qua máy ép dừng bao lâu", "3 ngày qua máy chạy thế nào", "5 ngày qua máy ép 3 hỏng mấy lần",
    "3 ngày qua trạm ép", "3 ngày qua khâu X", "3 ngày qua lò 2",
]
FALSE = [
    "wa", "wafer", "kiwa", "line_A3",
]

loi = [("True", c) for c in TRUE if f(c) is not True] + [("False", c) for c in FALSE if f(c) is not False]
for k, c in loi:
    print("SAI ky vong %s: %r" % (k, c))
n = len(TRUE) + len(FALSE)
print(("DAT — %d loi / %d ca" if not loi else "HONG — %d loi / %d ca") % (len(loi), n))
sys.exit(1 if loi else 0)
