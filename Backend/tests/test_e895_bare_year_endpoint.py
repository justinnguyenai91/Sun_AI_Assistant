# -*- coding: utf-8 -*-
"""KHOAN-E895 (GS E895(2), option (B) adapter): a bare year as a khoang
endpoint field value.

(a) A ticket whose tu/den endpoint values are exactly one year
('2025' / '2026', optionally with its year word) must answer
2025-01-01..2026-11-21 on the real path (ticket -> to_legacy_obj ->
kiem_khung -> doi_moc, today fixed at 2026-11-21), never HoiLai
khoang_la. The doi_moc range is measured BEFORE the decision-engine
range clamp; one extra check below shows the clamp result under the
unchanged cut law (12 months for production: from 2025-12-01).
(b) Unchanged: C0 day range, Y1 year-with-word vi/ko, Y2-ko
month+year endpoints. One bare-year end plus one concrete day end
(tu='2025', den='9/11') follows the existing shared-year law: the
end takes the start year, 2025-01-01..2025-11-09 (recorded here, not
guessed; before this round it asked back khoang_la because the bare
start could not be read at all).
(c) Not a bare year: '25', '20255', '2025abc' as an endpoint still
ask back khoang_la; a '2025' product code in a non-tu/den field
changes nothing (C0 range kept, code arg kept). The gate lives only
on tu/den field values: _parse_time_span('2025') and
_single_period_subframe('2025') still return None.
Out of scope (not fixed, not asserted as a range): 'nam 2025 va
2026' as one unsplit phrase, a value with other words besides the
year ('2025 thang 3' stays on the old path), quarters (next round,
after M1 E894 merges).
Real path, no LLM / MES / DB / Redis. Hangul here is written as
\\u escapes.

Run: python tests/test_e895_bare_year_endpoint.py (from Backend, python3).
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
        print("SAI ", name, "->", repr(got)[:400])


from app.planner import hieu_cau as _hc  # noqa: E402
from app.planner import kieu_thoi_gian as _kt  # noqa: E402
from app.planner import ticket_adapter as _ta  # noqa: E402
from app.planner.decision_engine import _clamp_time_range  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

_HN = _dt.date(2026, 11, 21)
_BG = _dt.datetime(2026, 11, 21, 10, 0, tzinfo=_dt.timezone.utc)


def _ticket(tg, extra=None):
    tk = {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["san_luong"],
          "thoi_gian": tg}
    if extra:
        tk.update(extra)
    return tk


def _khoang(whole, tu, den):
    return {"kieu": "khoang", "nguyen_van": whole,
            "tu_nguyen_van": tu, "den_nguyen_van": den}


def _via_kh(cau, tk):
    leg = _ta.to_legacy_obj(copy.deepcopy(tk), question=cau)
    kh = kiem_khung(leg, cau, {})
    if not isinstance(kh, dict):
        return None, None, leg
    return kh, kh.get("thoi_gian"), leg


def _moc(fr):
    return _kt.doi_moc(fr, _HN, _BG, "san_xuat") if isinstance(fr, dict) else None


def _no_composed(fr, cau):
    cc = _hc._chuan(cau)
    bd = _hc._bo_dau(cc)
    stack = [fr]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            for k, v in node.items():
                if isinstance(v, str) and k.endswith("_nguyen_van"):
                    if _hc._la_chuoi_con(v, cc, bd) is None:
                        return False
                elif isinstance(v, (dict, list)):
                    stack.append(v)
        elif isinstance(node, list):
            stack.extend(node)
    return True


def _range_is(name, cau, tg, frm, to, extra=None):
    _kh, fr, _leg = _via_kh(cau, _ticket(tg, extra))
    m = _moc(fr)
    check(name, isinstance(fr, dict) and fr.get("kieu") == "khoang"
          and isinstance(m, dict) and (m.get("from"), m.get("to")) == (frm, to)
          and _no_composed(fr, cau), (fr, m))


def _khoang_la(name, cau, tg):
    _kh, fr, _leg = _via_kh(cau, _ticket(tg))
    m = _moc(fr)
    check(name, isinstance(fr, dict) and fr.get("kieu") == "khoang"
          and isinstance(m, _kt.HoiLai) and getattr(m, "ly_do", None) == "khoang_la",
          (fr, m))

# --- (a) bare-year endpoints ------------------------------------------
_range_is("a Y1-en: from 2025 to 2026",
          "output from 2025 to 2026",
          _khoang("from 2025 to 2026", "2025", "2026"),
          "2025-01-01", "2026-11-21")
_range_is("a Y3-vi: tu 2025 den 2026",
          "san luong tu 2025 den 2026",
          _khoang("tu 2025 den 2026", "2025", "2026"),
          "2025-01-01", "2026-11-21")
_range_is("a Y3-en: 2025 .. 2026",
          "output 2025 .. 2026",
          _khoang("2025 .. 2026", "2025", "2026"),
          "2025-01-01", "2026-11-21")
_range_is("a Y3-ko: 2025 .. 2026",
          "2025 .. 2026 \uc0dd\uc0b0\ub7c9\ub7c9",
          _khoang("2025 .. 2026", "2025", "2026"),
          "2025-01-01", "2026-11-21")
_range_is("a Y2-vi: split tu/den, nguyen_van is the whole question",
          "san luong tu 2025 den 2026",
          _khoang("san luong tu 2025 den 2026", "2025", "2026"),
          "2025-01-01", "2026-11-21")
_range_is("a Y2-en: split tu/den, nguyen_van is the whole question",
          "output from 2025 to 2026",
          _khoang("output from 2025 to 2026", "2025", "2026"),
          "2025-01-01", "2026-11-21")

# --- (a) endpoint sub-frame shape + _frame_range verification ---------
_kh, fr, _leg = _via_kh("san luong tu 2025 den 2026",
                       _ticket(_khoang("tu 2025 den 2026", "2025", "2026")))
check("a shape: bare-year sub-frames match the Y1 shape",
      isinstance(fr, dict) and fr.get("tu") == {"kieu": "ngay_ten", "nguyen_van": "2025",
                                                "nam_nguyen_van": "2025"}
      and fr.get("den") == {"kieu": "ngay_ten", "nguyen_van": "2026",
                             "nam_nguyen_van": "2026"}, fr)
check("a _frame_range: endpoints are whole years",
      isinstance(fr, dict) and isinstance(fr.get("tu"), dict) and isinstance(fr.get("den"), dict)
      and _ta._frame_range(fr["tu"], _HN) == ("2025-01-01", "2025-12-31")
      and _ta._frame_range(fr["den"], _HN) == ("2026-01-01", "2026-12-31"), fr)

# --- (a) clamp under the unchanged cut law (extra line, law not changed)
_clamped = _clamp_time_range({"entity": "production",
                               "filters": {"from": "2025-01-01", "to": "2026-11-21"}})
check("a clamp: doi_moc range cut to 2025-12-01..2026-11-21 by the existing 12-month law",
      _clamped.get("filters") == {"from": "2025-12-01", "to": "2026-11-21"}
      and _clamped.get("range_clamped", {}).get("applied_from") == "2025-12-01"
      and _clamped.get("range_clamped", {}).get("applied_to") == "2026-11-21", _clamped)

# --- (b) unchanged ------------------------------------------------------
_range_is("b C0: tu 3/11 den 9/11",
          "san luong tu 3/11 den 9/11",
          _khoang("tu 3/11 den 9/11", "3/11", "9/11"),
          "2026-11-03", "2026-11-09")
_range_is("b Y1-vi: nam 2025 .. nam 2026",
          "san luong tu nam 2025 den nam 2026",
          _khoang("tu nam 2025 den nam 2026", "nam 2025", "nam 2026"),
          "2025-01-01", "2026-11-21")
_range_is("b Y1-ko: 2025nyun .. 2026nyun",
          "2025\ub144\ubd80\ud130 2026\ub144\uae4c\uc9c0",
          _khoang("2025\ub144\ubd80\ud130 2026\ub144\uae4c\uc9c0",
                   "2025\ub144", "2026\ub144"),
          "2025-01-01", "2026-11-21")
_range_is("b Y2-ko: month+year endpoints, already answered before",
          "2025\ub144 1\uc6d4\ubd80\ud130 2025\ub144 12\uc6d4\uae4c\uc9c0",
          _khoang("2025\ub144 1\uc6d4\ubd80\ud130 2025\ub144 12\uc6d4\uae4c\uc9c0",
                   "2025\ub144 1\uc6d4", "2025\ub144 12\uc6d4"),
          "2025-01-01", "2025-12-31")
_range_is("b mixed: tu 2025 + den 9/11 follows the existing shared-year law",
          "san luong tu 2025 den 9/11",
          _khoang("tu 2025 den 9/11", "2025", "9/11"),
          "2025-01-01", "2025-11-09")


# --- (c) not a bare year -----------------------------------------------
_khoang_la("c '25' endpoint still asks back khoang_la",
           "san luong tu 25 den 2026",
           _khoang("tu 25 den 2026", "25", "2026"))
_khoang_la("c '20255' endpoint still asks back khoang_la",
           "san luong tu 2025 den 20255",
           _khoang("tu 2025 den 20255", "2025", "20255"))
_khoang_la("c '2025abc' endpoint still asks back khoang_la",
           "san luong tu 2025abc den 2026",
           _khoang("tu 2025abc den 2026", "2025abc", "2026"))
check("c gate: _bare_year_subframe rejects non-year values",
      _ta._bare_year_subframe("25") is None
      and _ta._bare_year_subframe("20255") is None
      and _ta._bare_year_subframe("2025abc") is None
      and _ta._bare_year_subframe("2025 thang 3") is None
      and _ta._bare_year_subframe("nam 2025 nam") is None,
      [_ta._bare_year_subframe(v) for v in ("25", "20255", "2025abc", "2025 thang 3")])
check("c gate: trailing year word still yields a whole-year sub-frame",
      _ta._bare_year_subframe("2025 year") == {"kieu": "ngay_ten", "nguyen_van": "2025 year",
                                                "nam_nguyen_van": "2025 year"}
      and _ta._bare_year_subframe("2025 nam") == {"kieu": "ngay_ten", "nguyen_van": "2025 nam",
                                                   "nam_nguyen_van": "2025 nam"}
      and _ta._frame_range(_ta._bare_year_subframe("2025 year"), _HN) == ("2025-01-01", "2025-12-31"))
check("c scope: the engine span parser itself is unchanged for a bare year",
      _ta._parse_time_span("2025") is None
      and _ta._single_period_subframe("2025") is None)
_kh, fr, leg = _via_kh("san luong tu 3/11 den 9/11",
                      _ticket(_khoang("tu 3/11 den 9/11", "3/11", "9/11"),
                              extra={"doi_tuong": [{"loai": "serial", "nguyen_van": "2025"}]}))
_m = _moc(fr)
check("c code: '2025' as a product code (not tu/den) changes nothing",
      isinstance(_m, dict) and (_m.get("from"), _m.get("to")) == ("2026-11-03", "2026-11-09")
      and isinstance(leg, dict) and (leg.get("args") or {}).get("code") == "2025", (fr, _m, leg))

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))

