# -*- coding: utf-8 -*-
"""KHOAN-B9-NHOM5-V1 (group 5): two time-frame completion rules in the
ticket adapter. Expectations are stated from the rules in words; all
tickets and sentences below are hand-written for this test.

Rule 1 (trong_ngay, day = today, no start mark): a frame that declares
"today" (ngay vi_tri=nay) and names no start mark and no end other than
"until now" is the working day so far: the time engine's own
dau_ngay_lam_viec -> bay_gio reading (the same values a fully marked
frame carries). The adapter completes those two marks; a frame naming
an hour, an end-of-shift end, or another day is left exactly as sent.

Rule 2 (tu_moc_den_nay start anchor): the moc sub-frame names a start
point. The time engine reads a "from the start of <period>" span as a
moc whose end is today (the period is still running) and a whole past
period span as the period itself; both name the same start point, so a
prefix moc span matches the descriptor when its start equals the
descriptor's own start and its end is the descriptor's end or today.
A descriptor that computes no range (a unit with no position) falls
through to the named-date descriptor the ticket also carries.

Run: python tests/test_khoan_nhom5.py (from Backend).
Last line "DAT — 0 loi / N ca".
"""
import io
import os
import sys
from datetime import date, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import hieu_cau  # noqa: E402
from app.planner import kieu_thoi_gian as kt  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402

ERRORS = []
COUNT = [0]


def check(name, ok, detail=""):
    COUNT[0] += 1
    if not ok:
        ERRORS.append(name)
        print("SAI %s %s" % (name, detail))


def ticket(**over):
    base = {
        "loai_cau": "du_lieu", "cong_cu": "", "chi_so": [], "y_dinh": "",
        "nha_may": "", "nha_may_nguyen_van": "",
        "thoi_gian": {"kieu": "khong_co", "nguyen_van": "", "don_vi": "",
                      "vi_tri": "", "so_nguyen_van": "", "ngay_nguyen_van": "",
                      "thang_nguyen_van": "", "nam_nguyen_van": "", "bat_dau": "",
                      "ket_thuc": "", "gio_bat_dau_nguyen_van": "",
                      "gio_ket_thuc_nguyen_van": "", "ca_nguyen_van": "",
                      "tu_nguyen_van": "", "den_nguyen_van": ""},
        "doi_tuong": [], "pham_vi": [], "chia_theo": [],
        "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
        "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
        "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
        "tham_chieu": "khong", "thieu": [],
        "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": [],
    }
    base.update(over)
    return base


def _tg_ticket(**tg_over):
    tk = ticket(cong_cu="san_luong", chi_so=["actual_production_qty"],
                doi_tuong=[{"loai": "line", "nguyen_van": "CA01"}])
    tk["thoi_gian"].update(tg_over)
    return tk


def _ftg(tk):
    return (ta.to_legacy_obj(tk).get("khung") or {}).get("thoi_gian") or {}


# --- Rule 1: trong_ngay / today with no start mark gets the day-so-far marks
_f = _ftg(_tg_ticket(kieu="trong_ngay", nguyen_van="hnay", vi_tri="nay"))
check("today, both marks empty -> working-day start to now",
      _f.get("bat_dau") == "dau_ngay_lam_viec" and _f.get("ket_thuc") == "bay_gio"
      and _f.get("ngay") == {"vi_tri": "nay"}, _f)
_f = _ftg(_tg_ticket(kieu="trong_ngay", nguyen_van="hnay", vi_tri="nay",
                     ket_thuc="bay_gio"))
check("today, only end marked as now -> start completed",
      _f.get("bat_dau") == "dau_ngay_lam_viec" and _f.get("ket_thuc") == "bay_gio", _f)
_f = _ftg(_tg_ticket(kieu="trong_ngay", nguyen_van="tu 7h sang toi gio",
                     vi_tri="nay", bat_dau="gio", gio_bat_dau_nguyen_van="7h sang",
                     ket_thuc="bay_gio"))
check("today with an hour start is left as sent",
      _f.get("bat_dau") == "gio" and "dau_ngay_lam_viec" not in str(_f), _f)
_f = _ftg(_tg_ticket(kieu="trong_ngay", nguyen_van="hom qua", vi_tri="truoc"))
check("yesterday with no marks is NOT completed (no rule for a past day)",
      "bat_dau" not in _f and "ket_thuc" not in _f, _f)
_f = _ftg(_tg_ticket(kieu="trong_ngay", nguyen_van="hnay", vi_tri="nay",
                     ket_thuc="het_ca"))
check("today ending at end-of-shift is left as sent",
      "bat_dau" not in _f and _f.get("ket_thuc") == "het_ca", _f)
_kh = hieu_cau.kiem_khung(
    ta.to_legacy_obj(_tg_ticket(kieu="trong_ngay", nguyen_van="hnay", vi_tri="nay")),
    "san luong hnay cua line CA01", {})
check("kiem_khung keeps the completed today frame",
      isinstance(_kh, dict)
      and (_kh.get("thoi_gian") or {}).get("bat_dau") == "dau_ngay_lam_viec", _kh)
_today = date(2026, 11, 4)
_rg = kt.doi_moc({"kieu": "trong_ngay", "nguyen_van": "hnay",
                  "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ngay_lam_viec",
                  "ket_thuc": "bay_gio"},
                 _today, datetime(2026, 11, 4, 10, 30, tzinfo=kt.VN), "san_xuat")
check("the completed frame resolves to today",
      isinstance(_rg, dict) and str(_rg.get("from"))[:10] == "2026-11-04"
      and str(_rg.get("to"))[:10] == "2026-11-04", _rg)

# --- Rule 2: tu_moc_den_nay start anchor
_f = _ftg(_tg_ticket(kieu="tu_moc_den_nay", nguyen_van="từ đầu tháng 9 đến giờ",
                     don_vi="thang", thang_nguyen_van="tháng 9"))
check("unit without position falls through to the named-month descriptor",
      (_f.get("moc") or {}).get("kieu") == "ngay_ten", _f)
_f = _ftg(_tg_ticket(kieu="tu_moc_den_nay", nguyen_van="từ đầu tháng này đến giờ",
                     don_vi="thang", vi_tri="nay"))
check("start of the running month builds a ky_lich moc",
      (_f.get("moc") or {}).get("kieu") == "ky_lich"
      and (_f.get("moc") or {}).get("don_vi") == "thang", _f)
_f = _ftg(_tg_ticket(kieu="tu_moc_den_nay", nguyen_van="từ tháng trước tới nay",
                     don_vi="thang", vi_tri="truoc"))
check("whole past month anchor still builds its moc (control)",
      (_f.get("moc") or {}).get("kieu") == "ky_lich"
      and (_f.get("moc") or {}).get("vi_tri") == "truoc", _f)
_f = _ftg(_tg_ticket(kieu="tu_moc_den_nay", nguyen_van="từ đầu năm tới nay"))
check("no descriptor fields -> no moc (control)", "moc" not in _f, _f)
_f = _ftg(_tg_ticket(kieu="tu_moc_den_nay", nguyen_van="từ đầu tháng 9 đến giờ",
                     don_vi="thang", thang_nguyen_van="tháng 9"))
_rg = kt.doi_moc(_f, date.today(),
                 datetime.now(kt.VN).replace(hour=12, minute=0), "san_xuat")
check("the named-month moc resolves from that month's first day to today",
      isinstance(_rg, dict)
      and str(_rg.get("from"))[:10] == "%04d-09-01" % date.today().year
      and str(_rg.get("to"))[:10] == date.today().isoformat(), _rg)

if ERRORS:
    print("HONG — %d loi / %d ca" % (len(ERRORS), COUNT[0]))
    sys.exit(1)
print("DAT — 0 loi / %d ca" % COUNT[0])
