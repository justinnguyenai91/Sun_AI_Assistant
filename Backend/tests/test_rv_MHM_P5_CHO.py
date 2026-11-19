# -*- coding: utf-8 -*-
"""Cham cheo MUSE-R-MHM-P5-CHO: cac ca THAM DO T3 (khong phai test do tren ma cua bai).

Migrated from thu_ghep (KHOAN-E669-M4-P5CHO-LOI-THOI-V1): C4 (GS E422/E423)
removed thu_ghep; the merge decision is now read from the selector's ticket
by apply_ticket. Reply words below appear only as case labels; the ticket
carries the window (or its absence).

Dropped (b) — positive merge by reply wording only; equivalent cases in
test_one_brain_ask_back_reply.py:
- "rv ghep: 8h-9h30", "rv ghep: hom nay tu 8h den 9h30",
  "rv ghep: 08:00-09:30 dang HH:MM", "rv ghep: tu 8 gio den 9 gio 30 (chu)"
  -> "a1 merge: ticket kept, waiting machine filled, window kept";
- "rv ghep: EN from 8am to 9:30am"
  -> "d2 en reply, window only -> merge, same ticket as ko".
"""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.planner import cho_bo_sung as CB  # noqa: E402

VN = timezone(timedelta(hours=7))
BAY_GIO = datetime(2026, 10, 21, 15, 20, 40, tzinfo=VN)
CAU_GOC = "Đếm số serial đi qua máy EOLE 1"
EOLE = [{"nguyen_van": "máy EOLE 1", "loai": "may"}]
EOLE2 = [{"nguyen_van": "máy EOLE 2", "loai": "may"}]
FROM = "2026-10-21T08:00:00+07:00"
TO = "2026-10-21T09:30:00+07:00"


def _muc():
    return {"tool": "dem_serial", "cau_goc": CAU_GOC, "thieu": "khung_gio",
            "luc": BAY_GIO.isoformat()}


def _ticket(tool="dem_serial", kind="data", tham_chieu=True, window=True,
            doi_tuong=None, missing=None, kieu=None):
    khung = {"tham_chieu_cau_truoc": tham_chieu}
    if window:
        khung["thoi_gian"] = {"kieu": "time_window", "from": FROM, "to": TO}
    elif kieu is not None:
        khung["thoi_gian"] = {"kieu": kieu}
    else:
        khung["thoi_gian"] = {"kieu": "khong_co"}
    if doi_tuong is not None:
        khung["doi_tuong"] = doi_tuong
    return {"kind": kind, "tool": tool, "args": {},
            "missing": list(missing or []), "khung": khung}


def _hop(ticket, bay_gio=BAY_GIO):
    return CB.apply_ticket(_muc(), ticket, bay_gio=bay_gio, nha_may="TMS",
                           nha_may_goc="TMS", doi_tuong_cho=EOLE)


def _ghep(r):
    return (isinstance(r, dict) and r["khung"].get("doi_tuong") == EOLE
            and r["khung"].get("thoi_gian") == {"kieu": "time_window",
                                                "from": FROM, "to": TO})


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
    m = CB.ghi("dem_serial", CAU_GOC, "khung_gio", luc=BAY_GIO)
    _kiem("rv ghi: du 4 khoa", set(m) == {"tool", "cau_goc", "thieu", "luc"})
    _kiem("rv ghep: dung 10 phut van ghep (hop dong: qua >10 phut moi khong ghep)",
          _ghep(_hop(_ticket(), bay_gio=BAY_GIO + timedelta(minutes=10))))
    _kiem("rv khong ghep: 10 phut 1 giay",
          _hop(_ticket(), bay_gio=BAY_GIO + timedelta(minutes=10, seconds=1)) is None)
    _kiem("rv khong ghep: cau moi du y cho may khac (EOLE 2) co khung gio",
          _hop(_ticket(doi_tuong=EOLE2)) is None)
    _kiem("rv khong ghep: cau moi du y bang EN cho cung may",
          _hop(_ticket(tham_chieu=False, doi_tuong=EOLE)) is None)
    _kiem("rv khong ghep: sang nay mot minh (chi co ngay, khong co khung gio)",
          _hop(_ticket(window=False, kieu="ngay")) is None)
    print("%s — %d loi / %d ca" % ("DAT" if not LOI else "HONG", len(LOI), SO_CA[0]))
    sys.exit(1 if LOI else 0)


if __name__ == "__main__":
    main()
