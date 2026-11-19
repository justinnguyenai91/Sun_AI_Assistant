# -*- coding: utf-8 -*-
"""Unit tests for MUSE-MHM-P5-CHO: cho_bo_sung.ghi / apply_ticket.

Migrated from thu_ghep (KHOAN-E669-M4-P5CHO-LOI-THOI-V1): C4 (GS E422/E423)
removed thu_ghep, so the merge decision is now read from the selector's
ticket by apply_ticket, never from a reply string. Reply words below appear
only as case labels for traceability to the old cases; no test reads them.

Dropped (b): "ghep: gio ro -> ghep cau goc + loi dap" — a positive merge by
reply wording only; equivalent: test_one_brain_ask_back_reply.py::"a1 merge:
ticket kept, waiting machine filled, window kept".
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
FROM = "2026-10-21T08:00:00+07:00"
TO = "2026-10-21T09:30:00+07:00"


def _muc(**kw):
    d = {"tool": "dem_serial", "cau_goc": CAU_GOC, "thieu": "khung_gio",
         "luc": BAY_GIO.isoformat()}
    d.update(kw)
    return d


def _ticket(tool="dem_serial", kind="data", tham_chieu=True, window=True,
            doi_tuong=None, missing=None):
    khung = {"tham_chieu_cau_truoc": tham_chieu}
    if window:
        khung["thoi_gian"] = {"kieu": "time_window", "from": FROM, "to": TO}
    else:
        khung["thoi_gian"] = {"kieu": "khong_co"}
    if doi_tuong is not None:
        khung["doi_tuong"] = doi_tuong
    return {"kind": kind, "tool": tool, "args": {},
            "missing": list(missing or []), "khung": khung}


_MAC_DINH = object()


def _hop(ticket, bay_gio=BAY_GIO, muc=_MAC_DINH, doi_tuong_cho=EOLE,
         nha_may="TMS", nha_may_goc="TMS"):
    if muc is _MAC_DINH:
        muc = _muc()
    return CB.apply_ticket(muc, ticket, bay_gio=bay_gio, nha_may=nha_may,
                           nha_may_goc=nha_may_goc, doi_tuong_cho=doi_tuong_cho)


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
    _kiem("ghi: du 4 khoa", set(m) == {"tool", "cau_goc", "thieu", "luc"})
    _kiem("ghi: giu nguyen gia tri", m["tool"] == "dem_serial" and m["cau_goc"] == CAU_GOC
          and m["thieu"] == "khung_gio" and m["luc"] == BAY_GIO.isoformat())
    _kiem("khong ghep: qua han 30 phut",
          _hop(_ticket(), bay_gio=BAY_GIO + timedelta(minutes=30)) is None)
    _kiem("khong ghep: doi nha may TMS -> DJVN",
          _hop(_ticket(), nha_may="DJVN") is None)
    _kiem("khong ghep: cam on (ticket has no window)",
          _hop(_ticket(window=False)) is None)
    _kiem("khong ghep: filler 'ừ' (ticket has no window)",
          _hop(_ticket(window=False)) is None)
    _kiem("khong ghep: cau moi du y thang (full question names the object, no reference)",
          _hop(_ticket(tham_chieu=False, doi_tuong=EOLE)) is None)
    _kiem("khong ghep: cum chua doc duoc truoc P4 (ticket has no window)",
          _hop(_ticket(window=False)) is None)
    _kiem("khong ghep: thieu khac khung_gio thi khong doan bang gio",
          _hop(_ticket(), muc=_muc(thieu="may")) is None)
    _kiem("khong ghep: muc hong / thieu khoa",
          _hop(_ticket(), muc=None) is None
          and CB.apply_ticket({}, _ticket(), bay_gio=BAY_GIO) is None
          and _hop(_ticket(), muc=_muc(luc="khong-phai-ngay")) is None)
    print("%s — %d loi / %d ca" % ("DAT" if not LOI else "HONG", len(LOI), SO_CA[0]))
    sys.exit(1 if LOI else 0)


if __name__ == "__main__":
    main()
