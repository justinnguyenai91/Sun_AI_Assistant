# -*- coding: utf-8 -*-
"""Don vi cho MUSE-MHM-P5-CHO: cho_bo_sung.ghi / thu_ghep.

Ky vong lay tu de bai (khong sao chep bang/regex san pham):
- ghi tao muc {tool, cau_goc, thieu, luc};
- thu_ghep chi ghep khi loi dap co khung gio theo bo doc thoi gian chung,
  trong 10 phut, cung nha may, va khong phai cau moi du y;
- moi truong hop khac tra None (khong doan, khong ghep doi).
"""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.planner.cho_bo_sung import ghi, thu_ghep  # noqa: E402

VN = timezone(timedelta(hours=7))
BAY_GIO = datetime(2026, 10, 21, 15, 20, 40, tzinfo=VN)
CAU_GOC = "Đếm số serial đi qua máy EOLE 1"


def _muc(**kw):
    d = {"tool": "dem_serial", "cau_goc": CAU_GOC, "thieu": "khung_gio",
         "luc": BAY_GIO.isoformat()}
    d.update(kw)
    return d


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
    _kiem("ghi: du 4 khoa", set(m) == {"tool", "cau_goc", "thieu", "luc"})
    _kiem("ghi: giu nguyen gia tri", m["tool"] == "dem_serial" and m["cau_goc"] == CAU_GOC
          and m["thieu"] == "khung_gio" and m["luc"] == BAY_GIO.isoformat())
    _kiem("ghep: gio ro -> ghep cau goc + loi dap",
          thu_ghep(_muc(), "từ 8h đến 9h30", bay_gio=BAY_GIO, nha_may="TMS", nha_may_goc="TMS")
          == CAU_GOC + " từ 8h đến 9h30")
    _kiem("khong ghep: qua han 30 phut",
          thu_ghep(_muc(), "từ 8h đến 9h30", bay_gio=BAY_GIO + timedelta(minutes=30),
                     nha_may="TMS", nha_may_goc="TMS") is None)
    _kiem("khong ghep: doi nha may TMS -> DJVN",
          thu_ghep(_muc(), "từ 8h đến 9h30", bay_gio=BAY_GIO, nha_may="DJVN", nha_may_goc="TMS") is None)
    _kiem("khong ghep: cam on",
          thu_ghep(_muc(), "Cảm ơn nhé", bay_gio=BAY_GIO, nha_may="TMS", nha_may_goc="TMS") is None)
    _kiem("khong ghep: filler 'ừ' (khong co khung gio)",
          thu_ghep(_muc(), "ừ", bay_gio=BAY_GIO, nha_may="TMS", nha_may_goc="TMS") is None)
    _kiem("khong ghep: cau moi du y thang (khong ghep doi)",
          thu_ghep(_muc(), "Đếm số serial đi qua máy EOLE 1 từ 08h00 đến 09h30",
                     bay_gio=BAY_GIO, nha_may="TMS", nha_may_goc="TMS") is None)
    _kiem("khong ghep: cum chua doc duoc truoc P4",
          thu_ghep(_muc(), "Từ sáng tới giờ", bay_gio=BAY_GIO, nha_may="TMS", nha_may_goc="TMS") is None)
    _kiem("khong ghep: thieu khac khung_gio thi khong doan bang gio",
          thu_ghep(_muc(thieu="may"), "từ 8h đến 9h30", bay_gio=BAY_GIO,
                     nha_may="TMS", nha_may_goc="TMS") is None)
    _kiem("khong ghep: muc hong / thieu khoa",
          thu_ghep(None, "từ 8h đến 9h30", bay_gio=BAY_GIO) is None
          and thu_ghep({}, "từ 8h đến 9h30", bay_gio=BAY_GIO) is None
          and thu_ghep(_muc(luc="khong-phai-ngay"), "từ 8h đến 9h30", bay_gio=BAY_GIO) is None)
    print(("DAT" if not LOI else "CO LOI") + " — %d loi / %d ca" % (len(LOI), SO_CA[0]))
    sys.exit(1 if LOI else 0)


if __name__ == "__main__":
    main()
