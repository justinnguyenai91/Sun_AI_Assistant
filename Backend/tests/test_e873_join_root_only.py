# -*- coding: utf-8 -*-
"""KHOAN-E873 (GS E873): only the ROOT frame's whole period phrase may be
joined across a separating word (_joined_phrase_span); a sub-frame (moc,
tu/den, ngay) keeps the one-substring rule.

DO: test_32r_v4 R7 'output since the start of the month' -> the moc
'start of month' used to join across 'the' and read as 'start of the
month', so the turn answered 2026-10-01..2026-10-21 instead of asking
back. Worse, 'since the start of last month' with the same moc would
silently answer this month. Now both ask back.
Real path, no LLM / MES / DB / Redis: ticket dict ->
ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung -> doi_moc, today
fixed at 2026-10-21, now 21:30 (so the E195 root-join cases read
14:00 / 19:00 .. 21:30). Questions and tickets are written for the
test (E54); expectations come from de-bai.md, not from the code.

Run: python tests/test_e873_join_root_only.py (from Backend, python3).
"""
import copy
import datetime as _dt
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false",
                   "DATABASE_ENABLED": "false"})

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])


from app.planner import kieu_thoi_gian as _kt  # noqa: E402
from app.planner import ticket_adapter as _ta  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

_VN = _dt.timezone(_dt.timedelta(hours=7))
_HN = _dt.date(2026, 10, 21)
_BG = _dt.datetime(2026, 10, 21, 21, 30, tzinfo=_VN)
_THANG10 = {"from": "2026-10-01", "to": "2026-10-21"}


def _ticket(tg):
    return {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["san_luong"],
            "thoi_gian": tg}


def _run(cau, tg):
    # to_legacy_obj normalises the frame (vi_tri -> ngay.vi_tri) but drops
    # its moc sub-frame (probe: LEG-TG kept only kieu + nguyen_van), so the
    # moc under test is installed on the CONVERTED frame afterwards;
    # kiem_khung -> doi_moc is still the real path under test. A frame
    # kiem_khung drops (no thoi_gian) reads as khong_ro for doi_moc, the
    # same rejected-frame fallback kiem_khung_thoi_gian applies
    # (hieu_cau.py:2402-2403) -> HoiLai kieu_la.
    leg = _ta.to_legacy_obj(copy.deepcopy(_ticket(tg)), question=cau)
    _fr0 = leg.get("khung", {}).get("thoi_gian") if isinstance(leg, dict) else None
    if isinstance(tg.get("moc"), dict) and isinstance(_fr0, dict):
        _fr0["moc"] = copy.deepcopy(tg["moc"])
    kh = kiem_khung(leg, cau, {})
    if not isinstance(kh, dict):
        return None
    fr = kh.get("thoi_gian")
    return _kt.doi_moc(fr if isinstance(fr, dict) else {"kieu": "khong_ro"},
                     _HN, _BG, "san_xuat")


def _moc(nv, don_vi="thang", vi_tri="nay"):
    return {"kieu": "ky_lich", "nguyen_van": nv, "don_vi": don_vi, "vi_tri": vi_tri}


def _tu_moc(nv_goc, nv_moc):
    return {"kieu": "tu_moc_den_nay", "nguyen_van": nv_goc, "moc": _moc(nv_moc)}


def _matches(r, exp):
    return (isinstance(r, dict) and str(r.get("from"))[:10] == exp["from"]
            and str(r.get("to"))[:10] == exp["to"])


# (1) R7: moc 'start of month' must NOT join across 'the'.
r = _run("output since the start of the month",
         _tu_moc("since the start of the month", "start of month"))
check("R7 moc joined across 'the' asks back", isinstance(r, _kt.HoiLai), r)

# (2) Same moc must NOT join across 'last' (silent wrong month).
r = _run("output since the start of last month",
         _tu_moc("since the start of last month", "start of month"))
check("'start of last month' moc asks back, never this month",
      isinstance(r, _kt.HoiLai) and not _matches(r, _THANG10), r)

# (3) VI guard (R7 raw row 3): a paraphrased moc in another language asks back.
r = _run("sản lượng từ đầu tháng tới giờ",
         _tu_moc("từ đầu tháng tới giờ", "start of the month"))
check("VI sentence, paraphrased EN moc asks back", isinstance(r, _kt.HoiLai), r)

# (4) Counter: moc matching exactly one substring still yields the range.
r = _run("output since the start of the month",
         _tu_moc("since the start of the month", "start of the month"))
check("moc exact substring -> Oct 1..21", _matches(r, _THANG10), r)

# (5) Counter VI: moc 'đầu tháng' is one substring -> Oct 1..21.
r = _run("sản lượng từ đầu tháng tới giờ",
         _tu_moc("từ đầu tháng tới giờ", "đầu tháng"))
check("VI moc exact substring -> Oct 1..21", _matches(r, _THANG10), r)

# (6) Root join still works (E195): ROOT nguyen_van joins across 'TMS'.
r = _run("hôm nay TMS từ 2h chiều tới giờ",
         {"kieu": "trong_ngay", "nguyen_van": "hôm nay từ 2h chiều tới giờ",
          "vi_tri": "nay", "bat_dau": "gio", "ket_thuc": "bay_gio",
          "gio_bat_dau_nguyen_van": "2h chiều"})
check("root VI phrase joined across 'TMS' -> 14:00..21:30",
      isinstance(r, dict) and r.get("gio_tu") == "14:00"
      and r.get("gio_den") == "21:30", r)

# (7) Root join still works (E195 KO).
r = _run("오늘 TMS 오후 7시부터 지금까지 생산량",
         {"kieu": "trong_ngay", "nguyen_van": "오늘 오후 7시부터 지금까지",
          "vi_tri": "nay", "bat_dau": "gio", "ket_thuc": "bay_gio",
          "gio_bat_dau_nguyen_van": "오후 7시"})
check("root KO phrase joined across 'TMS' -> 19:00..21:30",
      isinstance(r, dict) and r.get("gio_tu") == "19:00"
      and r.get("gio_den") == "21:30", r)

print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
