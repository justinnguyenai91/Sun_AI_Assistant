# -*- coding: utf-8 -*-
"""E909: the doi_moc path reads the Factory Configuration day start.

Expectations are hand-written from the ticket (de-bai.md), never copied
from product code. Today is fixed at 2026-11-20; every case goes through
the real path ticket -> to_legacy_obj -> kiem_khung -> doi_moc (the
BAO-KHOANH-E904M4 probe shape). Unset -> every doi_moc mark keeps the
old 06:00 results (control table, probed on the base first); set '07:00'
-> the marks move to 07:00; set '07:30' -> they move by the minute;
reset restores 06:00; two asyncio tasks keep different day starts.
Run from Backend: python3 tests/test_e909_doi_moc_day_start.py
"""
import asyncio
import copy
import io
import os
import sys
from datetime import date, datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.ai import day_start  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import kieu_thoi_gian as KT  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner.domain_registry import get_registry as _get_reg  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402
from app.planner import tool_selector as TS  # noqa: E402

VN = timezone(timedelta(hours=7))
D19 = date(2026, 11, 19)
D20 = date(2026, 11, 20)
D21 = date(2026, 11, 21)
fails = 0
n = 0


def check(name, cond, detail=""):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI  " + name + ("  -> %r" % (detail,) if detail else ""))


def at(d, hhmm):
    return datetime(d.year, d.month, d.day, int(hhmm[:2]), int(hhmm[3:5]), tzinfo=VN)


def _tg(**kw):
    b = {"kieu": "khong_co", "nguyen_van": "", "don_vi": "", "vi_tri": "", "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "", "nam_nguyen_van": "", "bat_dau": "", "ket_thuc": "", "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "", "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""}
    b.update(kw)
    return b


def _tk(**kw):
    b = {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["actual_production_qty"], "y_dinh": "", "nha_may": "", "nha_may_nguyen_van": "", "thoi_gian": _tg(), "doi_tuong": [], "pham_vi": [], "chia_theo": [], "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""}, "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""}, "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []}, "tham_chieu": "khong", "thieu": [], "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}
    b.update(kw)
    return b


def _resolve(tk, cum, now, loai="san_xuat"):
    fr = kiem_khung(ta.to_legacy_obj(copy.deepcopy(tk)), cum, {})
    if not isinstance(fr, dict) or not isinstance(fr.get("thoi_gian"), dict):
        return ("khong_co_khung", fr)
    r = KT.doi_moc(fr["thoi_gian"], D20, now, loai)
    if isinstance(r, dict):
        return (r.get("from"), r.get("to"), r.get("gio_tu"), r.get("gio_den"))
    return ("hoi_lai", getattr(r, "ly_do", r))


def _dau(cum):
    return _tk(thoi_gian=_tg(kieu="trong_ngay", nguyen_van=cum, vi_tri="nay", bat_dau="dau_ngay_lam_viec", ket_thuc="bay_gio"))


def _hom(cum):
    return _tk(thoi_gian=_tg(kieu="ky_lich", nguyen_van=cum, don_vi="ngay", vi_tri="nay"))


def _dong(cum, end):
    return _tk(thoi_gian=_tg(kieu="trong_ngay", nguyen_van=cum, vi_tri="truoc", bat_dau="gio", ket_thuc="gio", gio_bat_dau_nguyen_van="15:00", gio_ket_thuc_nguyen_van=end))


def _win():
    return TS._time_window_for_frame({"kieu": "trong_ngay", "nguyen_van": "x", "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ngay_lam_viec", "ket_thuc": "bay_gio"}, None, D20)


_REG = _get_reg()


def _cut(gio_den, now):
    real = gio_vn.bay_gio
    try:
        gio_vn.bay_gio = lambda now_=None: now
        return TS._cut_open_period({"from": D20.isoformat(), "to": D21.isoformat(), "gio_tu": "20:00", "gio_den": gio_den}, {"entity": "production"}, None, _REG)
    finally:
        gio_vn.bay_gio = real


DAU = [("vi", "t\u1eeb7 \u0111\u1ea7u ng\u00e0y l\u00e0m vi\u1ec7c \u0111\u1ebfn gi\u1edd"),
       ("en", "from the start of the working day until now"),
       ("ko", "\uadfc\ubb34\uc77c \uc2dc\uc791\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0")]
HOM = [("vi", "h\u00f4m nay"), ("en", "today"), ("ko", "\uc624\ub298")]
# (locale, whole phrase with %s = end phrase, end phrase with %s = hour)
DONG = [("vi", "t\u1eeb7 15:00 h\u00f4m qua \u0111\u1ebfn %s s\u00e1ng nay", "%s s\u00e1ng nay"),
        ("en", "from 15:00 yesterday to %s this morning", "%s this morning"),
        ("ko", "\uc5b4\uc81c 15:00\ubd80\ud130 \uc624\ub298 %s\uae4c\uc9c0", "\uc624\ub298 %s")]


def _dong_case(loc, hhmm):
    for _l, _cum, _end in DONG:
        if _l == loc:
            return _cum % (_end % hhmm), _end % hhmm
    raise KeyError(loc)

# ---------------------------------------------------------------- unset: 06:00
check("helper unset is 06:00", KT._day_start_hhmm() == "06:00" and KT._day_start_hm() == (6, 0))
check("default constant kept for app.py", KT._GIO_MAC_DINH == "06:00")
for _loc, _cum in DAU:
    check("unset %s dau_ngay 10:00 -> gio_tu 06:00" % _loc,
          _resolve(_dau(_cum), _cum, at(D20, "10:00")) == (D20.isoformat(), D20.isoformat(), "06:00", "10:00"),
          _resolve(_dau(_cum), _cum, at(D20, "10:00")))
    check("unset %s dau_ngay 05:30 -> chua_vao_ca" % _loc,
          _resolve(_dau(_cum), _cum, at(D20, "05:30")) == ("hoi_lai", "chua_vao_ca"),
          _resolve(_dau(_cum), _cum, at(D20, "05:30")))
for _loc, _cum in HOM:
    check("unset %s hom nay -> gio_tu 06:00" % _loc,
          _resolve(_hom(_cum), _cum, at(D20, "10:00")) == (D20.isoformat(), D20.isoformat(), "06:00", None),
          _resolve(_hom(_cum), _cum, at(D20, "10:00")))
    check("unset %s hom nay (kho) carries no day-start hour" % _loc,
          _resolve(_hom(_cum), _cum, at(D20, "10:00"), "kho") == (D20.isoformat(), D20.isoformat(), None, None),
          _resolve(_hom(_cum), _cum, at(D20, "10:00"), "kho"))
for _loc, _cum_t, _end_t in DONG:
    _cum, _end = _cum_t % (_end_t % "06:00"), _end_t % "06:00"
    check("unset %s closed end 06:00 -> D19..D20 06:00" % _loc,
          _resolve(_dong(_cum, _end), _cum, at(D20, "10:00")) == (D19.isoformat(), D20.isoformat(), "15:00", "06:00"),
          _resolve(_dong(_cum, _end), _cum, at(D20, "10:00")))
check("unset window dau_ngay starts T06:00", (_win() or {}).get("start") == "2026-11-20T06:00+07:00", _win())
check("unset E750 06:30 is cut", _cut("06:30", at(D20, "10:00")).get("to") == D20.isoformat(), _cut("06:30", at(D20, "10:00")))
check("unset E750 07:30 is cut", _cut("07:30", at(D20, "10:00")).get("to") == D20.isoformat(), _cut("07:30", at(D20, "10:00")))
_real = gio_vn.bay_gio
try:
    gio_vn.bay_gio = lambda now_=None: at(D20, "06:30")
    _out = TS._cut_open_period({"from": D19.isoformat(), "to": D20.isoformat(), "gio_tu": "20:00", "gio_den": "07:30"}, {"entity": "production"}, None, _REG)
    check("unset E750 at 06:30 period ending 07:30 is left at D20", _out.get("to") == D20.isoformat(), _out)
    _out = TS._cut_open_period({"from": D20.isoformat(), "to": D21.isoformat(), "gio_tu": "20:00", "gio_den": "07:30"}, {"entity": "production"}, None, _REG)
    check("unset E750 at 06:30 period from D20 is cut to D20", _out.get("to") == D20.isoformat(), _out)
finally:
    gio_vn.bay_gio = _real

# ---------------------------------------------------------------- set 07:00
_tok7 = day_start.set_day_start("07:00")
try:
    check("helper set 07:00", KT._day_start_hhmm() == "07:00" and KT._day_start_hm() == (7, 0))
    for _loc, _cum in DAU:
        check("07:00 %s dau_ngay 10:00 -> gio_tu 07:00" % _loc,
              _resolve(_dau(_cum), _cum, at(D20, "10:00")) == (D20.isoformat(), D20.isoformat(), "07:00", "10:00"),
              _resolve(_dau(_cum), _cum, at(D20, "10:00")))
        check("07:00 %s dau_ngay 06:30 -> chua_vao_ca" % _loc,
              _resolve(_dau(_cum), _cum, at(D20, "06:30")) == ("hoi_lai", "chua_vao_ca"),
              _resolve(_dau(_cum), _cum, at(D20, "06:30")))
        check("07:00 %s dau_ngay 07:30 -> gio_tu 07:00" % _loc,
              _resolve(_dau(_cum), _cum, at(D20, "07:30")) == (D20.isoformat(), D20.isoformat(), "07:00", "07:30"),
              _resolve(_dau(_cum), _cum, at(D20, "07:30")))
    for _loc, _cum in HOM:
        check("07:00 %s hom nay -> gio_tu 07:00" % _loc,
              _resolve(_hom(_cum), _cum, at(D20, "10:00")) == (D20.isoformat(), D20.isoformat(), "07:00", None),
              _resolve(_hom(_cum), _cum, at(D20, "10:00")))
    for _loc in ("vi", "en", "ko"):
        _cum, _end = _dong_case(_loc, "06:30")
        check("07:00 %s closed end 06:30 -> D19..D20 06:30" % _loc,
              _resolve(_dong(_cum, _end), _cum, at(D20, "10:00")) == (D19.isoformat(), D20.isoformat(), "15:00", "06:30"),
              _resolve(_dong(_cum, _end), _cum, at(D20, "10:00")))
        _cum, _end = _dong_case(_loc, "07:00")
        check("07:00 %s closed end 07:00 -> D19..D20 07:00" % _loc,
              _resolve(_dong(_cum, _end), _cum, at(D20, "10:00")) == (D19.isoformat(), D20.isoformat(), "15:00", "07:00"),
              _resolve(_dong(_cum, _end), _cum, at(D20, "10:00")))
        _cum, _end = _dong_case(_loc, "07:30")
        check("07:00 %s closed end 07:30 asks back" % _loc,
              _resolve(_dong(_cum, _end), _cum, at(D20, "10:00"))[0] == "hoi_lai",
              _resolve(_dong(_cum, _end), _cum, at(D20, "10:00")))
    check("07:00 window dau_ngay starts T07:00", (_win() or {}).get("start") == "2026-11-20T07:00+07:00", _win())
    check("07:00 E750 06:30 is kept whole", _cut("06:30", at(D20, "10:00")).get("to") == D21.isoformat(), _cut("06:30", at(D20, "10:00")))
    check("07:00 E750 07:00 is kept whole", _cut("07:00", at(D20, "10:00")).get("to") == D21.isoformat(), _cut("07:00", at(D20, "10:00")))
    check("07:00 E750 07:30 is cut", _cut("07:30", at(D20, "10:00")).get("to") == D20.isoformat(), _cut("07:30", at(D20, "10:00")))
    _real = gio_vn.bay_gio
    try:
        gio_vn.bay_gio = lambda now_=None: at(D20, "06:30")
        _out = TS._cut_open_period({"from": D19.isoformat(), "to": D20.isoformat(), "gio_tu": "20:00", "gio_den": "06:30"}, {"entity": "production"}, None, _REG)
        check("07:00 E750 at 06:30 the working day is still D19, frame kept", _out.get("to") == D20.isoformat(), _out)
        _out = TS._cut_open_period({"from": D19.isoformat(), "to": D20.isoformat(), "gio_tu": "20:00", "gio_den": "07:30"}, {"entity": "production"}, None, _REG)
        check("07:00 E750 at 06:30 period ending 07:30 is cut to D19", _out.get("to") == D19.isoformat(), _out)
        _out = TS._cut_open_period({"from": D20.isoformat(), "to": D21.isoformat(), "gio_tu": "20:00", "gio_den": "07:30"}, {"entity": "production"}, None, _REG)
        check("07:00 E750 at 06:30 period starting D20 is left whole to D21", _out.get("to") == D21.isoformat(), _out)
    finally:
        gio_vn.bay_gio = _real
finally:
    day_start.reset(_tok7)


# ---------------------------------------------------------------- set 07:30 (minute)
_tok730 = day_start.set_day_start("07:30")
try:
    check("helper set 07:30", KT._day_start_hhmm() == "07:30" and KT._day_start_hm() == (7, 30))
    check("07:30 dau_ngay 10:00 -> gio_tu 07:30",
          _resolve(_dau(DAU[0][1]), DAU[0][1], at(D20, "10:00")) == (D20.isoformat(), D20.isoformat(), "07:30", "10:00"),
          _resolve(_dau(DAU[0][1]), DAU[0][1], at(D20, "10:00")))
    check("07:30 hom nay -> gio_tu 07:30",
          _resolve(_hom(HOM[0][1]), HOM[0][1], at(D20, "10:00")) == (D20.isoformat(), D20.isoformat(), "07:30", None),
          _resolve(_hom(HOM[0][1]), HOM[0][1], at(D20, "10:00")))
    _cum, _end = _dong_case("vi", "07:30")
    check("07:30 closed end 07:30 -> D19..D20 07:30",
          _resolve(_dong(_cum, _end), _cum, at(D20, "10:00")) == (D19.isoformat(), D20.isoformat(), "15:00", "07:30"),
          _resolve(_dong(_cum, _end), _cum, at(D20, "10:00")))
    check("07:30 window dau_ngay starts T07:30", (_win() or {}).get("start") == "2026-11-20T07:30+07:00", _win())
    check("07:30 E750 07:30 is kept whole", _cut("07:30", at(D20, "10:00")).get("to") == D21.isoformat(), _cut("07:30", at(D20, "10:00")))
finally:
    day_start.reset(_tok730)

# ---------------------------------------------------------------- reset -> 06:00 again
check("reset restores the default", day_start.current_day_start() == (6, 0) and KT._day_start_hhmm() == "06:00")
check("after reset dau_ngay 10:00 -> gio_tu 06:00",
      _resolve(_dau(DAU[0][1]), DAU[0][1], at(D20, "10:00")) == (D20.isoformat(), D20.isoformat(), "06:00", "10:00"),
      _resolve(_dau(DAU[0][1]), DAU[0][1], at(D20, "10:00")))

# ---------------------------------------------------------------- asyncio isolation


async def _task(value, out, key):
    token = day_start.set_day_start(value)
    try:
        await asyncio.sleep(0)
        out[key] = _resolve(_dau(DAU[0][1]), DAU[0][1], at(D20, "10:00"))
        await asyncio.sleep(0)
        out[key + "_again"] = KT._day_start_hhmm()
    finally:
        day_start.reset(token)


async def _run_both():
    out = {}
    await asyncio.gather(_task("07:00", out, "a"), _task("08:30", out, "b"))
    return out


_seen = asyncio.run(_run_both())
check("two asyncio tasks keep different day starts",
      _seen.get("a") == (D20.isoformat(), D20.isoformat(), "07:00", "10:00")
      and _seen.get("a_again") == "07:00"
      and _seen.get("b") == (D20.isoformat(), D20.isoformat(), "08:30", "10:00")
      and _seen.get("b_again") == "08:30", _seen)
check("day start is back to the default after both tasks", day_start.current_day_start() == (6, 0))

print("Passed: %d/%d" % (n - fails, n))
sys.exit(1 if fails else 0)

