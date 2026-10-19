# -*- coding: utf-8 -*-
"""MUSE-C14 tester: ca pha. LOT = True ky vong nhung ra False."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app.planner.dau_hieu_thoi_gian import co_tu_chi_ky as f

TRUE = [
 "3 ngày qua sản lượng", "2 tuần qua OEE line A", "5 ngày qua lỗi gì", "5 ngay qua loi gi", "3 ngay qua san luong",
 "3 ngày qua năng suất ra sao", "3 ngày qua doanh thu", "7 ngày qua hiệu suất", "3 ngày qua downtime",
 "3 ngày qua dừng máy bao nhiêu", "3 ngày qua tồn kho", "3 ngày qua kết quả", "2 tuần qua NG nhiều nhất",
 "3 ngày qua tỷ lệ NG", "3 ngay qua ty le ng", "tuần qua sản lượng", "tuần qua năng suất", "tháng qua doanh thu",
 "mấy ngày qua sản xuất thế nào", "3 ngày qua tình hình", "3 ngày qua cho tôi xem", "3 ngày qua báo cáo",
 "3 ngày qua nhà máy TMS", "3 ngày qua FAC01", "3 ngày qua máy nào hỏng", "24 giờ qua sản lượng",
 "Last_Week", "last_month", "this_week", "previous_quarter", "prev_3_days", "last_3_days", "past_two_weeks",
 "hum wa", "hôm wa", "bữa wa", "hum nay", "HUM WA line A", "hum_wa",
 "3 ngày qua\nsản lượng", "3 ngày qua  OEE", "2 ca qua。", "2 ca qua）",
 "yesterday", "지난주", "어제", "last week OEE", "3 days ago",
 # B69b (S1): "N don vi qua <may/kiem tra...>" mo ho "di qua" / "N ngay qua" -> giu True nhu goc 1dae49b
 # (bo sot = Sun dung ky cu = so sai im lang; bao nham chi hoi lai thua)
 "sản lượng 2 ca qua kiểm tra", "5 ngày qua máy ép", "3 tuần qua công đoạn hàn", "2 ca qua kiem tra",
]
FALSE = [
 "line_A3", "ma_last", "lastname", "last_known_good", "wa", "wafer", "kiwa", "3 tháng", "line_A3 2 ngày",
 "ma_prev", "x_this_week_y", "xlast_week",
]
bad = []
for s in TRUE:
    if not f(s): bad.append("LOT: %r" % s)
for s in FALSE:
    if f(s): bad.append("NHAM: %r" % s)
for x in (None, "", 5, b"hom qua", 3.2, [], "   "):
    try:
        if f(x): bad.append("non-str True %r" % (x,))
    except Exception as e:
        bad.append("raise %r %r" % (x, e))
for s in ("qua " * 25000, "_" * 100000, "hum " * 25000, "3 ngày qua " * 9000, "last_" * 20000, "3 " + "ngày " * 20000 + "qua x"):
    t = time.time(); f(s); d = time.time() - t
    if d > 0.5: bad.append("REDOS %.2fs %r" % (d, s[:12]))
print("\n".join(bad)); n = len(TRUE) + len(FALSE)
print(("DAT — 0 loi / %d ca" % n) if not bad else "HONG — %d loi / %d ca" % (len(bad), n))
sys.exit(1 if bad else 0)
