# -*- coding: utf-8 -*-
"""KHOAN-E934-2-TRUYEN-K-KHUNG-PHIEU-V1 — khung_tu_phieu passes the window
to the ask-back sentence.

Law (brief GS E934): when doi_moc answers a ticket frame with a reason
whose ds_* template needs parameters (khung_tuong_lai: k; khung_qua_nua_dem:
k, a, b), khung_tu_phieu must pass them, formatted exactly like the old
_hoi_khung branch (k = 'HH:MM–HH:MM' with an en dash, a = start, b = end).
Hours come from the frame itself (gio_bat_dau_nguyen_van /
gio_ket_thuc_nguyen_van, read through _chuan_gio) or from the resolver
HoiLai's own parameters when it names an hour. No readable hour -> raise
without parameters, as before (the E933-1 no-parameter variant covers the
render). Reasons that need no parameter keep reason + empty parameters.

Checks (expected values are hand-written from the brief, never copied
from the code under test):
  (a) a future-day ticket frame with hours (19:00-21:00, tomorrow) ->
      HoiLai('khung_tuong_lai') with tham_so k = '19:00–21:00'; rendered
      vi/en/ko contains the window and no '%(';
      hours taken from the resolver HoiLai's own gio_tu/gio_den when the
      frame names none, and one side from each source when split;
  (b) qua_nua_dem (22:00 -> 02:00) -> k, a, b correct, rendered vi/en/ko
      contains the window and both split windows, no '%(';
  (c) a frame with no readable hour (no hour fields, '19h'/'21h' spans
      _chuan_gio cannot read, only one side) -> HoiLai without parameters;
  (d) reasons that need no parameter (khung_nhieu_ngay, khung_dao,
      thieu_khung, khung_hong) keep reason + empty parameters;
  (e) the old _hoi_khung branch is unchanged (same sentence as the
      hand-written ds_thieu_khung text below) and doc_khung_gio still
      passes k/a/b for a midnight-crossing window.

Note on (b) and the khung_hong case of (d): on this base no resolver path
returns a HoiLai with ly_do 'qua_nua_dem' or 'khung_hong' (grep over
kieu_thoi_gian.py finds no such raise/return), so those two cases drive
khung_tu_phieu through doi_moc's documented return contract — a stubbed
HoiLai return — while the hours still come from the real frame. The
mapping entry itself (_KHUNG_PHIEU_LY_DO) already lists both reasons.

Run: python tests/test_e934_ticket_frame_k.py (from Backend).
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ.setdefault("BACKEND", "groq")

from app.adapters import dem_serial_service as D  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner import kieu_thoi_gian as KT  # noqa: E402

LOCALES = ("vi", "en", "ko")
BAD = ("%(", "%s", "%d")

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def _phieu(khung):
    try:
        return D.khung_tu_phieu(khung)
    except D.HoiLai as ex:
        return ex


def _clean(out, *needles):
    return (isinstance(out, str) and bool(out)
            and not any(b in out for b in BAD)
            and all(n in out for n in needles))


# (a) Future-day frame with hours, through the real resolver.
KHUNG_TUONG_LAI = {"thoi_gian": {"kieu": "ky_lich", "nguyen_van": "ngay mai 19:00 den 21:00",
                                "don_vi": "ngay", "vi_tri": "sau",
                                "gio_bat_dau_nguyen_van": "19:00",
                                "gio_ket_thuc_nguyen_van": "21:00"}}
_err = _phieu(KHUNG_TUONG_LAI)
check("(a) khung phieu ngay mai 19:00-21:00 -> HoiLai khung_tuong_lai",
      isinstance(_err, D.HoiLai) and _err.ly_do == "khung_tuong_lai",
      getattr(_err, "ly_do", _err))
if isinstance(_err, D.HoiLai):
    check("(a) tham_so k = '19:00–21:00'", _err.tham_so == {"k": "19:00–21:00"}, _err.tham_so)
    for _loc in LOCALES:
        check("(a) render/%s chua cua so, khong placeholder" % _loc,
              _clean(_err.text(_loc), "19:00–21:00"), _err.text(_loc))
        check("(a) cau/%s chua cua so, khong placeholder" % _loc,
              _clean(ktl.cau("ds_khung_tuong_lai", _loc, **_err.tham_so), "19:00–21:00"),
              ktl.cau("ds_khung_tuong_lai", _loc, **_err.tham_so))
else:
    check("(a) tham_so k = '19:00–21:00'", False, _err)

# (a) Hours from the resolver HoiLai's own parameters (frame names none).
KHUNG_KHONG_GIO = {"thoi_gian": {"kieu": "ky_lich", "nguyen_van": "ngay mai",
                                 "don_vi": "ngay", "vi_tri": "sau"}}
_sv_doi_moc = KT.doi_moc
try:
    KT.doi_moc = lambda *a, **k: D.HoiLai("tuong_lai", gio_tu="19:00", gio_den="21:00")
    _err = _phieu(KHUNG_KHONG_GIO)
    check("(a) gio tu tham so doi_moc -> khung_tuong_lai",
          isinstance(_err, D.HoiLai) and _err.ly_do == "khung_tuong_lai",
          getattr(_err, "ly_do", _err))
    check("(a) gio tu tham so doi_moc -> k = '19:00–21:00'",
          isinstance(_err, D.HoiLai) and _err.tham_so == {"k": "19:00–21:00"},
          getattr(_err, "tham_so", _err))
    # One side from each source: start from the resolver, end from the frame.
    KT.doi_moc = lambda *a, **k: D.HoiLai("tuong_lai", gio_tu="19:00")
    _err = _phieu({"thoi_gian": dict(KHUNG_TUONG_LAI["thoi_gian"], gio_bat_dau_nguyen_van="")})
    check("(a) gio tach nguon -> k = '19:00–21:00'",
          isinstance(_err, D.HoiLai) and _err.tham_so == {"k": "19:00–21:00"},
          getattr(_err, "tham_so", _err))
finally:
    KT.doi_moc = _sv_doi_moc

# (b) Midnight-crossing window (22:00 -> 02:00), via the doi_moc contract.
KHUNG_QUA_NUA_DEM = {"thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "tu 22:00 den 02:00",
                                  "ngay": {"vi_tri": "nay"}, "bat_dau": "gio",
                                  "gio_bat_dau_nguyen_van": "22:00", "ket_thuc": "gio",
                                  "gio_ket_thuc_nguyen_van": "02:00"}}
try:
    KT.doi_moc = lambda *a, **k: D.HoiLai("qua_nua_dem")
    _err = _phieu(KHUNG_QUA_NUA_DEM)
    check("(b) khung 22:00-02:00 -> HoiLai khung_qua_nua_dem",
          isinstance(_err, D.HoiLai) and _err.ly_do == "khung_qua_nua_dem",
          getattr(_err, "ly_do", _err))
    check("(b) tham_so k/a/b dung",
          isinstance(_err, D.HoiLai)
          and _err.tham_so == {"k": "22:00–02:00", "a": "22:00", "b": "02:00"},
          getattr(_err, "tham_so", _err))
    if isinstance(_err, D.HoiLai):
        for _loc in LOCALES:
            check("(b) render/%s chua cua so + hai khung tach, khong placeholder" % _loc,
                  _clean(_err.text(_loc), "22:00–02:00", "22:00–23:59", "00:00–02:00"),
                  _err.text(_loc))
finally:
    KT.doi_moc = _sv_doi_moc

# (c) No readable hour -> raise without parameters, as before.
_err = _phieu(KHUNG_KHONG_GIO)
check("(c) ngay mai khong gio -> khung_tuong_lai", isinstance(_err, D.HoiLai)
      and _err.ly_do == "khung_tuong_lai", getattr(_err, "ly_do", _err))
check("(c) ngay mai khong gio -> tham_so rong",
      isinstance(_err, D.HoiLai) and _err.tham_so == {}, getattr(_err, "tham_so", _err))
_err = _phieu({"thoi_gian": dict(KHUNG_TUONG_LAI["thoi_gian"],
                                 gio_bat_dau_nguyen_van="19h", gio_ket_thuc_nguyen_van="21h")})
check("(c) gio '19h'/'21h' khong doc duoc -> tham_so rong",
      isinstance(_err, D.HoiLai) and _err.tham_so == {}, getattr(_err, "tham_so", _err))
_err = _phieu({"thoi_gian": dict(KHUNG_TUONG_LAI["thoi_gian"], gio_ket_thuc_nguyen_van="")})
check("(c) chi co mot dau gio -> tham_so rong",
      isinstance(_err, D.HoiLai) and _err.tham_so == {}, getattr(_err, "tham_so", _err))

# (d) Reasons that need no parameter keep reason + empty parameters.
for _ten, _khung, _ly_do in (
        ("nhieu_ngay", {"thoi_gian": {"kieu": "gan_day", "nguyen_van": "3 ngay gan day",
                                       "don_vi": "ngay", "so_nguyen_van": "3"}}, "khung_nhieu_ngay"),
        ("dao", {"thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "tu 20h04 den 19h04",
                               "ngay": {"vi_tri": "nay"}, "bat_dau": "gio",
                               "gio_bat_dau_nguyen_van": "20h04", "ket_thuc": "gio",
                               "gio_ket_thuc_nguyen_van": "19h04"}}, "khung_dao"),
        ("thieu_khung", {"thoi_gian": {"kieu": "ky_lich", "nguyen_van": "hom nay",
                                       "don_vi": "ngay", "vi_tri": "nay"}}, "thieu_khung")):
    _err = _phieu(_khung)
    check("(d) %s -> %s" % (_ten, _ly_do), isinstance(_err, D.HoiLai)
          and _err.ly_do == _ly_do, getattr(_err, "ly_do", _err))
    check("(d) %s -> tham_so rong" % _ten, isinstance(_err, D.HoiLai)
          and _err.tham_so == {}, getattr(_err, "tham_so", _err))
try:
    KT.doi_moc = lambda *a, **k: D.HoiLai("khung_hong", x="gio la")
    _err = _phieu(KHUNG_KHONG_GIO)
    check("(d) khung_hong -> khung_hong", isinstance(_err, D.HoiLai)
          and _err.ly_do == "khung_hong", getattr(_err, "ly_do", _err))
    check("(d) khung_hong -> tham_so rong", isinstance(_err, D.HoiLai)
          and _err.tham_so == {}, getattr(_err, "tham_so", _err))
finally:
    KT.doi_moc = _sv_doi_moc

# (e) The old _hoi_khung branch is unchanged (same sentence).
DS_THIEU_KHUNG = (
    "Cho mình khung giờ cần đếm, ví dụ *từ 19h04 đến 20h04* (trong cùng một ngày).",
    "Please give the time window to count, e.g. *from 19:04 to 20:04* (within one day).",
    "\uc9d1\uacc4\ud560 \uc2dc\uac04\ub300\ub97c \uc54c\ub824 \uc8fc\uc138\uc694. \uc608: *19:04\ubd80\ud130 20:04\uae4c\uc9c0* (\uac19\uc740 \ub0a0 \uc548).")
_err = D._hoi_khung()
check("(e) _hoi_khung cu -> thieu_khung", _err.ly_do == "thieu_khung", _err.ly_do)
for _idx, _loc in enumerate(LOCALES):
    check("(e) _hoi_khung cu/%s cung chuoi" % _loc, _err.text(_loc) == DS_THIEU_KHUNG[_idx], _err.text(_loc))
try:
    D.doc_khung_gio("tu 22:00 den 02:00", None)
    _err2 = None
except D.HoiLai as _ex:
    _err2 = _ex
check("(e) doc_khung_gio 22:00-02:00 -> khung_qua_nua_dem",
      _err2 is not None and _err2.ly_do == "khung_qua_nua_dem", getattr(_err2, "ly_do", None))
check("(e) doc_khung_gio 22:00-02:00 -> k/a/b cu",
      _err2 is not None and _err2.tham_so == {"k": "22:00–02:00", "a": "22:00", "b": "02:00"},
      getattr(_err2, "tham_so", None))

print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
