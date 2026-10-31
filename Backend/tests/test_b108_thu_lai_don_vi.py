# -*- coding: utf-8 -*-
"""MUSE-B108 unit tests: thu_lai pure module (no /analyze, no MES).

Expectations are hand-written from the assignment, never copied from product
tables or regexes. Dates are fixed so period cases are deterministic.
"""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.dw import gio_vn
from app.planner import thu_lai as tl

fails = []
total = 0


def chk(name, got, want):
    global total
    total += 1
    if got != want:
        fails.append(name)
        print("SAI %s: got=%r want=%r" % (name, got, want))


NOW = datetime(2026, 8, 15, 12, 0, tzinfo=gio_vn.VN)
OLD = "2020-01-01T00:00:00+07:00"

# ghi / expiry / target
muc = tl.ghi("san luong line BA01 thang 8/2026", NOW)
chk("ghi-cau", muc["cau"], "san luong line BA01 thang 8/2026")
chk("ghi-luc", muc["luc"], NOW.isoformat())
chk("target-tu-cau-truoc", tl.cau_muc_tieu({"cau_truoc": muc}, None, NOW),
    "san luong line BA01 thang 8/2026")
chk("target-het-han", tl.cau_muc_tieu({"cau_truoc": {"cau": "x", "luc": OLD}}, None, NOW), None)
chk("target-sai-dang", tl.cau_muc_tieu({"cau_truoc": {"cau": "", "luc": NOW.isoformat()}}, None, NOW), None)
chk("target-cho-truoc", tl.cau_muc_tieu(
    {"cau_truoc": muc},
    {"cau_goc": "cau cho", "luc": NOW.isoformat()}, NOW), "cau cho")
chk("target-cho-het-han-roi-ve-cau-truoc", tl.cau_muc_tieu(
    {"cau_truoc": muc}, {"cau_goc": "cau cho", "luc": OLD}, NOW),
    "san luong line BA01 thang 8/2026")

# retry closed set
for t in ["thử lại", "Thử lại đi", "  làm lại  ", "try again", "TRY AGAIN", "retry", "다시 해줘", "다시 해주세요"]:
    chk("thu-lai-%s" % t, tl.la_thu_lai(t), True)
for t in ["", "thử lại nhé", "thử lại câu kia", "retry please", "thử lại cho tôi câu trước", "cảm ơn"]:
    chk("khong-thu-lai-%s" % t, tl.la_thu_lai(t), False)

# corrections (today = 2026-08-15, so "thang 9" = 2026-09)
Q = "sản lượng line BA01 tháng 8/2026 của TMS"
chk("sua-nha-may", tl.sua_cau(Q, "ý tôi là DJVN", NOW),
    "sản lượng line BA01 tháng 8/2026 của DJVN")
chk("sua-ky", tl.sua_cau(Q, "không, tháng 9", NOW),
    "sản lượng line BA01 tháng 9 của TMS")
chk("sua-line", tl.sua_cau(Q, "I meant line BA02", NOW),
    "sản lượng line BA02 tháng 8/2026 của TMS")
chk("sua-nha-may-khi-truoc-khong-co", tl.sua_cau(
    "sản lượng line BA01 tháng 8/2026", "ý tôi là DJVN", NOW),
    "sản lượng line BA01 tháng 8/2026 DJVN")
chk("sua-mo-ho", tl.sua_cau(Q, "không phải", NOW), None)
chk("sua-nhieu-nha-may", tl.sua_cau(Q, "DJVN và TMS", NOW), None)
chk("sua-khong-doi", tl.sua_cau(Q, "ý tôi là TMS", NOW), None)
chk("sua-thu-lai", tl.sua_cau(Q, "thử lại", NOW), None)
chk("sua-cau-day-du", tl.sua_cau(Q, "sản lượng line BA01 tháng 8/2026", NOW), None)

print("DAT — 0 loi / %d ca" % total if not fails else "CO LOI — %d loi / %d ca" % (len(fails), total))
sys.exit(1 if fails else 0)