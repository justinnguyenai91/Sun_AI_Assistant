# -*- coding: utf-8 -*-
"""KHOAN-E940-C2-V1 (GS E940 C2 + GS E955): two non-contiguous periods
carry a two-period frame while the user still sees the base ask-back.

Law (docs/kho-du-lieu-MES.md): H34 (two periods joined by 'va' that are
not contiguous are taken separately, one by one), H61 ('voi / so voi'
behaves like 'va'), H63-H66. V1 scope: the adapter attaches
khung['hai_ky'] = [single-period frame, single-period frame] (real
start order, each element exactly the frame a ticket naming only that
period carries) at frame level on precisely the tickets that ask back
for two non-contiguous periods (the listed-period branch and the
khoang comparison branch); khung['thoi_gian'] stays byte-identical to
the base ask-back. tool_selector resolves each element through the
same doi_moc as a single period and sets plan['hai_ky'] =
[{'from', 'to'}, {'from', 'to'}]; one element asking back drops the
whole plan pair. Nothing reads plan['hai_ky'] yet (V2).

Pre-code check recorded in XONG.txt: hieu_cau.kiem_khung does NOT keep
a frame-level 'hai_ky' key (its output carries only its known keys;
the thoi_gian ask-back frame itself survives byte-identical, the frame
is not dropped). The pair therefore travels on plan['khung'] from the
adapter frame, which reconcile_with_text reads.

Real path, no LLM / MES / DB / Redis: hand-written flat tickets (the
shapes of docs/phien/PHIEU-THAT-E933.md rows 4-6 for the comparison
cases) -> ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung ->
doi_moc, and tool_selector.reconcile_with_text / _hai_ky_ranges for
the plan. Today is fixed at 2026-12-31 through the gio_vn.hom_nay
hook, as in test_e940. Hangul is written as unicode escapes. Expected dates
are written from the law by hand; the no-year expectations are taken
from doi_moc on a single-period ticket, never hardcoded.

Run: python tests/test_e940_c2v1_two_period_frame.py (from Backend).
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


from app.dw import gio_vn as _gv  # noqa: E402
from app.planner import kieu_thoi_gian as kt  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

_HN = _dt.date(2026, 12, 31)
_BG = _dt.datetime(2026, 12, 31, 10, 0, tzinfo=_dt.timezone.utc)
_gv.hom_nay = lambda now=None: _HN


def _ticket(tg):
    return {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["san_luong"],
            "thoi_gian": tg}


def _leg_khung(cau, tg):
    leg = ta.to_legacy_obj(copy.deepcopy(_ticket(tg)), question=cau)
    return leg.get("khung") or {}


def _moc(fr):
    return kt.doi_moc(fr, _HN, _BG, "san_xuat") if isinstance(fr, dict) else None


def _range_of(fr):
    m = _moc(fr)
    return (m.get("from"), m.get("to")) if isinstance(m, dict) else None


def _single_range(cau, tg):
    return _range_of(_leg_khung(cau, tg).get("thoi_gian"))


def _plan(cau, khung):
    plan = {"kind": "data", "tool": "san_luong", "args": {},
            "khung": copy.deepcopy(khung)}
    return ts.reconcile_with_text(plan, cau, {})


def _pair_is(name, cau, tg, want):
    kh = _leg_khung(cau, tg)
    hk = kh.get("hai_ky")
    check(name + ": hai_ky present, 2 elements", isinstance(hk, list) and len(hk) == 2, kh)
    ranges = ts._hai_ky_ranges(kh, _BG, "san_xuat") if isinstance(hk, list) else None
    check(name + ": ranges", ranges == [{"from": a, "to": b} for a, b in want], ranges)
    return kh


def _ask_back_kept(name, cau, tg):
    kh = _leg_khung(cau, tg)
    fr = kh.get("thoi_gian")
    check(name + ": thoi_gian is the base ask-back byte for byte",
          fr == {"kieu": "khong_ro", "nguyen_van": tg.get("nguyen_van")}, fr)
    kk = kiem_khung({"loai_cau": "du_lieu", "tool": "san_luong", "args": None,
                     "missing": [], "khung": copy.deepcopy(kh)}, cau, {})
    fr2 = kk.get("thoi_gian") if isinstance(kk, dict) else None
    m = _moc(fr2)
    check(name + ": kiem_khung keeps the ask-back, doi_moc asks back",
          fr2 == fr and isinstance(m, kt.HoiLai) and m.ly_do == "kieu_la", (fr2, m))


def _khoang(tu, den, nv):
    return {"kieu": "khoang", "nguyen_van": nv,
            "tu_nguyen_van": tu, "den_nguyen_van": den}

# --- (a) comparison months with a stated year, vi/en/ko (khoang) ------
_A = [("2026-06-01", "2026-06-30"), ("2026-09-01", "2026-09-30")]
for _name, _cau, _tg in (
    ("a vi", "san luong thang 9 so voi thang 6 nam 2026",
     _khoang("thang 6 nam 2026", "thang 9 nam 2026", "thang 9 so voi thang 6 nam 2026")),
    ("a en", "output September versus June 2026",
     _khoang("June 2026", "September 2026", "September versus June 2026")),
    ("a ko", "9\uc6d4 \ub300\ube44 6\uc6d4",
     _khoang("6\uc6d4", "9\uc6d4", "9\uc6d4 \ub300\ube44 6\uc6d4")),
):
    _kh = _pair_is(_name, _cau, _tg, _A)
    _ask_back_kept(_name, _cau, _tg)
    _p = _plan(_cau, _kh)
    check(_name + ": plan['hai_ky']", _p.get("hai_ky") == [{"from": a, "to": b} for a, b in _A], _p.get("hai_ky"))

# --- (a2) no year stated, vi/en/ko: hai_ky present; the plan pair is ---
# --- exactly what doi_moc returns for each period asked alone ---------
for _name, _cau, _tg, _s1, _s2 in (
    ("a2 vi", "san luong thang 9 so voi thang 6",
     _khoang("thang 6", "thang 9", "thang 9 so voi thang 6"),
     ("san luong thang 6", {"kieu": "ngay_ten", "nguyen_van": "thang 6"}),
     ("san luong thang 9", {"kieu": "ngay_ten", "nguyen_van": "thang 9"})),
    ("a2 en", "output September versus June",
     _khoang("June", "September", "September versus June"),
     ("output June", {"kieu": "ngay_ten", "nguyen_van": "June"}),
     ("output September", {"kieu": "ngay_ten", "nguyen_van": "September"})),
    ("a2 ko", "9\uc6d4 \ub300\ube44 6\uc6d4",
     _khoang("6\uc6d4", "9\uc6d4", "9\uc6d4 \ub300\ube44 6\uc6d4"),
     ("6\uc6d4", {"kieu": "ngay_ten", "nguyen_van": "6\uc6d4"}),
     ("9\uc6d4", {"kieu": "ngay_ten", "nguyen_van": "9\uc6d4"})),
    ("a2 vi ngay_ten", "san luong thang 9 so voi thang 6",
     {"kieu": "ngay_ten", "nguyen_van": "thang 9 so voi thang 6"},
     ("san luong thang 6", {"kieu": "ngay_ten", "nguyen_van": "thang 6"}),
     ("san luong thang 9", {"kieu": "ngay_ten", "nguyen_van": "thang 9"})),
):
    _kh = _leg_khung(_cau, _tg)
    _hk = _kh.get("hai_ky")
    check(_name + ": hai_ky present despite the missing year",
          isinstance(_hk, list) and len(_hk) == 2, _kh)
    _want = [_single_range(*_s1), _single_range(*_s2)]
    check(_name + ": single periods resolve", all(_want), _want)
    _ranges = ts._hai_ky_ranges(_kh, _BG, "san_xuat")
    check(_name + ": plan pair equals the single-period ranges",
          _ranges == [{"from": a, "to": b} for a, b in _want], (_ranges, _want))
    _ask_back_kept(_name, _cau, _tg)

# --- (b) Q1 and Q3 2026, ky_lich and ngay_ten, vi/en -------------------
_B = [("2026-01-01", "2026-03-31"), ("2026-07-01", "2026-09-30")]
for _name, _cau, _tg in (
    ("b vi ky_lich", "loi Q1 va Q3 2026", {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "Q1 va Q3 2026"}),
    ("b vi ngay_ten", "loi Q1 va Q3 2026", {"kieu": "ngay_ten", "nguyen_van": "Q1 va Q3 2026"}),
    ("b en ngay_ten", "output Q1 and Q3 2026", {"kieu": "ngay_ten", "nguyen_van": "Q1 and Q3 2026"}),
):
    _kh = _pair_is(_name, _cau, _tg, _B)
    _ask_back_kept(_name, _cau, _tg)
    _p = _plan(_cau, _kh)
    check(_name + ": plan['hai_ky']", _p.get("hai_ky") == [{"from": a, "to": b} for a, b in _B], _p.get("hai_ky"))

# --- (c) years 2023 and 2025, written order and reversed --------------
_C = [("2023-01-01", "2023-12-31"), ("2025-01-01", "2025-12-31")]
for _name, _cau, _tg in (
    ("c vi", "san luong nam 2023 va 2025", {"kieu": "ngay_ten", "nguyen_van": "nam 2023 va 2025"}),
    ("c vi reversed", "san luong nam 2025 va 2023", {"kieu": "ngay_ten", "nguyen_van": "nam 2025 va 2023"}),
):
    _kh = _pair_is(_name, _cau, _tg, _C)
    _p = _plan(_cau, _kh)
    check(_name + ": plan['hai_ky'] sorted by real start",
          _p.get("hai_ky") == [{"from": a, "to": b} for a, b in _C], _p.get("hai_ky"))

# --- (d) contiguous pairs: no hai_ky, one merged range as on the root -
for _name, _cau, _tg, _want in (
    ("d vi thang 7+8", "san luong thang 7 va thang 8 nam 2026",
     {"kieu": "ngay_ten", "nguyen_van": "thang 7 va thang 8 nam 2026"}, ("2026-07-01", "2026-08-31")),
    ("d vi Q1+Q2", "loi Q1 va Q2 2026",
     {"kieu": "ky_lich", "don_vi": "quy", "nguyen_van": "Q1 va Q2 2026"}, ("2026-01-01", "2026-06-30")),
    ("d vi khoang thang 7 so voi thang 6", "san luong thang 7 so voi thang 6 nam 2026",
     _khoang("thang 6 nam 2026", "thang 7 nam 2026", "thang 7 so voi thang 6 nam 2026"), ("2026-06-01", "2026-07-31")),
):
    _kh = _leg_khung(_cau, _tg)
    check(_name + ": no hai_ky", "hai_ky" not in _kh, _kh)
    check(_name + ": merged range as on the root",
          _range_of(_kh.get("thoi_gian")) == _want, (_kh.get("thoi_gian"), _want))
    _p = _plan(_cau, _kh)
    check(_name + ": no plan['hai_ky']", "hai_ky" not in _p, _p.get("hai_ky"))

# --- (e) three periods / a single period: no hai_ky, base behaviour ---
for _name, _cau, _tg in (
    ("e vi 3 ky", "san luong thang 6 va thang 9 va thang 12 nam 2026",
     {"kieu": "ngay_ten", "nguyen_van": "thang 6 va thang 9 va thang 12 nam 2026"}),
    ("e vi 1 ky", "san luong thang 6 nam 2026",
     {"kieu": "ngay_ten", "nguyen_van": "thang 6 nam 2026"}),
):
    _kh = _leg_khung(_cau, _tg)
    check(_name + ": no hai_ky", "hai_ky" not in _kh, _kh)
    _p = _plan(_cau, _kh)
    check(_name + ": no plan['hai_ky']", "hai_ky" not in _p, _p.get("hai_ky"))
check("e vi 3 ky: thoi_gian still asks back",
      _leg_khung("san luong thang 6 va thang 9 va thang 12 nam 2026",
                 {"kieu": "ngay_ten", "nguyen_van": "thang 6 va thang 9 va thang 12 nam 2026"}).get("thoi_gian")
      == {"kieu": "khong_ro", "nguyen_van": "thang 6 va thang 9 va thang 12 nam 2026"})

# --- (f) one element asks back alone -> the whole plan pair drops -----
_FUT = {"kieu": "ky_lich", "nguyen_van": "quy sau", "don_vi": "quy", "vi_tri": "sau"}
check("f: the future element alone asks back (doi_moc HoiLai)",
      isinstance(_moc(_FUT), kt.HoiLai), _moc(_FUT))
_KH_F = {"thoi_gian": {"kieu": "khong_ro", "nguyen_van": "thang 6 va quy sau"},
         "hai_ky": [{"kieu": "ngay_ten", "nguyen_van": "thang 6 nam 2026"}, _FUT]}
check("f: _hai_ky_ranges drops the pair", ts._hai_ky_ranges(_KH_F, _BG, "san_xuat") is None,
      ts._hai_ky_ranges(_KH_F, _BG, "san_xuat"))
_p = _plan("thang 6 va quy sau", _KH_F)
check("f: no plan['hai_ky'] when one element asks back", "hai_ky" not in _p, _p.get("hai_ky"))

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))
