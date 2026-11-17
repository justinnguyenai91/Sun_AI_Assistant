# -*- coding: utf-8 -*-
"""Kiem thu lop doi chieu ket qua LLM voi loi goc (tool_selector.reconcile_with_text).

Each case checks reconcile keeps the LLM ticket (GS E500, E312/1B.5).
Chay:  python tests/test_reconcile.py      (tu thu muc Backend). Khong goi LLM / MES.
"""
import copy
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import tool_selector as ts  # noqa: E402

fails = 0


def check(name, cond, got=None):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def rec(tool, entity, args, text, ctx=None):
    plan = {"kind": "data", "tool": tool, "entity": entity, "args": copy.deepcopy(args)}
    return ts.reconcile_with_text(plan, text, ctx or {})


# 1. GS E500 (E312/1B.5): reconcile keeps the LLM ticket.
p = rec("san_luong", "production", {"factory": "DJVN", "group_by": ["line"], "detail": True},
        "Liệt kê PO đang chạy hôm qua")
check("PO dang chay keeps san_luong", p["tool"] == "san_luong" and p["entity"] == "production", p)
p = rec("lich_san_xuat", "production_schedule", {"factory": "DJVN", "group_by": ["line"], "detail": True},
        "Liệt kê PO đang chạy hôm qua")
check("PO dang chay keeps lich_san_xuat", p["tool"] == "lich_san_xuat" and p["entity"] == "production_schedule", p)

# 2. GS E500 (E312/1B.5): reconcile keeps the LLM ticket.
p = rec("loi", "defect", {"factory": "FAC01", "group_by": ["line"]},
        "thống kê lỗi nhiều nhất của mỗi line trong tháng 04/2026 đi")
check("loi nhieu nhat moi line keeps [line]", p["args"].get("group_by") == ["line"], p["args"])
p = rec("loi", "defect", {"factory": "FAC01", "group_by": ["line", "symptom"]},
        "thống kê lỗi nhiều nhất của mỗi line trong tháng 04/2026 đi")
check("loi nhieu nhat moi line keeps [line, symptom]", p["args"].get("group_by") == ["line", "symptom"], p["args"])
check("ky thang 4", (p["args"].get("from"), p["args"].get("to")) == ("2026-04-01", "2026-04-30"), p["args"])

# 2b. GS E500 (E312/1B.5): reconcile keeps the LLM ticket.
p = rec("loi", "defect", {"factory": "FAC01", "group_by": ["month", "line"]},
        "thống kê lỗi theo tháng cho mình từ đầu năm đến giờ, mình muốn biết lỗi nào xảy ra nhiều nhất ở line nào")
check("cau kep keeps [month, line]", p["args"].get("group_by") == ["month", "line"], p["args"])

# 3. Khong hoi loai loi -> KHONG them symptom
p = rec("loi", "defect", {"factory": "FAC01", "group_by": ["line", "month"]},
        "thống kê tỷ lệ lỗi từ tháng 1/2026 đến tháng 8/2026 theo line và theo tháng")
check("ty le loi line x thang giu nguyen", p["args"].get("group_by") == ["line", "month"], p["args"])

# 4. (KHOAN-BO-DOC-GIO-HOI-SAU #4) hai ca _names_data da xoa cung ham chet; hanh vi "dang" /
# "hom qua" khong con duong san pham nao ghim (S2 xac nhan khong con diem goi san pham).

# 5. Khong co tu khoa uu tien -> giu cong cu LLM chon
p = rec("san_luong", "production", {"factory": "TMS", "group_by": ["line"]}, "sản lượng hôm nay theo line")
check("giu san_luong", p["tool"] == "san_luong", p)

print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
