# -*- coding: utf-8 -*-
"""Cham cheo MUSE-R-MHM-P5-CHO: cac ca THAM DO T3 (khong phai test do tren ma cua bai).

Muc dich: kiem tra thu_ghep cua bai M2 voi cac cau vi/ko/en THAT cung lop
ma bai khong liet ke, bang cach goi ham cong khai (khong sao chep regex/bang
cua san pham). Ky vong lay tu hop dong de bai: chi ghep khi loi dap co
khung gio theo bo doc chung, trong 10 phut, cung nha may, va khong phai cau
moi du y cho chinh cong cu do.

Ket qua mong doi: DAT tren ma cua bai (cham); ModuleNotFoundError tren goc
(chua co app.planner.cho_bo_sung). File nay KHONG chung minh mot loi nao
tren ma cua bai — xem REVIEW.md (ket luan: khong con loi).
"""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.planner.cho_bo_sung import ghi, thu_ghep  # noqa: E402

VN = timezone(timedelta(hours=7))
BAY_GIO = datetime(2026, 10, 21, 15, 20, 40, tzinfo=VN)
CAU_GOC = "Đếm số serial đi qua máy EOLE 1"


def _muc():
    return {"tool": "dem_serial", "cau_goc": CAU_GOC, "thieu": "khung_gio",
            "luc": BAY_GIO.isoformat()}


LOI = []
SO_CA = [0]


def _kiem(ten, dk):
    SO_CA[0] += 1
    if dk:
        print("OK  ", ten)
    else:
        print("SAI ", ten)
        LOI.append(ten)


def main():
    m = ghi("dem_serial", CAU_GOC, "khung_gio", luc=BAY_GIO)
    _kiem("rv ghi: du 4 khoa", set(m) == {"tool", "cau_goc", "thieu", "luc"})
    _kiem("rv ghep: 8h-9h30 (khong co tu/den)",
          thu_ghep(_muc(), "8h-9h30", bay_gio=BAY_GIO, nha_may="TMS", nha_may_goc="TMS")
          == CAU_GOC + " 8h-9h30")
    _kiem("rv ghep: hom nay tu 8h den 9h30",
          thu_ghep(_muc(), "hôm nay từ 8h đến 9h30", bay_gio=BAY_GIO,
                     nha_may="TMS", nha_may_goc="TMS")
          == CAU_GOC + " hôm nay từ 8h đến 9h30")
    _kiem("rv ghep: 08:00-09:30 dang HH:MM",
          thu_ghep(_muc(), "từ 08:00 đến 09:30", bay_gio=BAY_GIO,
                     nha_may="TMS", nha_may_goc="TMS")
          == CAU_GOC + " từ 08:00 đến 09:30")
    _kiem("rv ghep: tu 8 gio den 9 gio 30 (chu)",
          thu_ghep(_muc(), "từ 8 giờ đến 9 giờ 30", bay_gio=BAY_GIO,
                     nha_may="TMS", nha_may_goc="TMS")
          == CAU_GOC + " từ 8 giờ đến 9 giờ 30")
    _kiem("rv ghep: EN from 8am to 9:30am",
          thu_ghep(_muc(), "from 8am to 9:30am", bay_gio=BAY_GIO,
                     nha_may="TMS", nha_may_goc="TMS")
          == CAU_GOC + " from 8am to 9:30am")
    _kiem("rv ghep: dung 10 phut van ghep (hop dong: qua >10 phut moi khong ghep)",
          thu_ghep(_muc(), "từ 8h đến 9h30", bay_gio=BAY_GIO + timedelta(minutes=10),
                     nha_may="TMS", nha_may_goc="TMS")
          == CAU_GOC + " từ 8h đến 9h30")
    _kiem("rv khong ghep: 10 phut 1 giay",
          thu_ghep(_muc(), "từ 8h đến 9h30",
                     bay_gio=BAY_GIO + timedelta(minutes=10, seconds=1),
                     nha_may="TMS", nha_may_goc="TMS") is None)
    _kiem("rv khong ghep: cau moi du y cho may khac (EOLE 2) co khung gio",
          thu_ghep(_muc(), "Đếm serial máy EOLE 2 từ 8h đến 9h30", bay_gio=BAY_GIO,
                     nha_may="TMS", nha_may_goc="TMS") is None)
    _kiem("rv khong ghep: cau moi du y bang EN cho cung may",
          thu_ghep(_muc(), "Count serials through machine EOLE 1 from 8am to 9:30am",
                     bay_gio=BAY_GIO, nha_may="TMS", nha_may_goc="TMS") is None)
    _kiem("rv khong ghep: sang nay mot minh (bo doc chung chi ra ngay, khong ra khung gio; "
          "cau truc tiep cung may cung hoi lai khung gio)",
          thu_ghep(_muc(), "sáng nay", bay_gio=BAY_GIO,
                     nha_may="TMS", nha_may_goc="TMS") is None)
    print(("DAT" if not LOI else "CO LOI") + " — %d loi / %d ca" % (len(LOI), SO_CA[0]))
    sys.exit(1 if LOI else 0)


if __name__ == "__main__":
    main()
