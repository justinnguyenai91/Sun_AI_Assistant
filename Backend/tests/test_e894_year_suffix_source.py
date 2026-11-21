# -*- coding: utf-8 -*-
"""KHOAN-E894 (GS E893/E894): the Korean year suffix in
_split_composed_endpoint comes from ontology.khung.year_suffix_markers,
not from literals in hieu_cau.py (E869 pattern).

(a) The 6 ko cases of BAO-KHOANH-E892M1 through the real path (flat
ticket -> ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung ->
kieu_thoi_gian.doi_moc, today fixed at 2026-11-21) answer exactly as
before the move (1-5 the same ranges, 6 HoiLai khoang_la); vi control
'tu 3/11 den 9/11' answers 2026-11-03..09.
(b) Missing ontology key -> no crash. Measured: the E892 cases 1-5 do
NOT depend on the key — their endpoints are year-first (the suffix
split rejects them by its condition (b)) or carry no year — so they
answer unchanged, as do case 6 and the vi/en controls. The change is
confined to token-before-year ko endpoints (E863 a/b/c): with the key
they split and answer; without it the split returns None and the
frame drops (asks back, never answers wrong).
(c) hieu_cau.py holds no year-suffix literal, neither as an escape nor
as a raw char (the bai59 ratchet pin for it is removed in the same
round; other pre-existing pinned Hangul strings are untouched).
Run: python tests/test_e894_year_suffix_source.py (from Backend)."""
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


from app.planner import hieu_cau as _hc  # noqa: E402
from app.planner import kieu_thoi_gian as _kt  # noqa: E402
from app.planner import ticket_adapter as _ta  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

_HN = _dt.date(2026, 11, 21)
_BG = _dt.datetime(2026, 11, 21, 10, 0, tzinfo=_dt.timezone.utc)


def _ticket(tg):
    return {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["san_luong"],
            "thoi_gian": tg}


def _via_kh(cau, tk):
    leg = _ta.to_legacy_obj(copy.deepcopy(tk), question=cau)
    kh = kiem_khung(leg, cau, {})
    if not isinstance(kh, dict):
        return None, None
    return kh, kh.get("thoi_gian")


def _moc(fr):
    return _kt.doi_moc(fr, _HN, _BG, "san_xuat") if isinstance(fr, dict) else None


def _khoang(whole, tu, den):
    return {"kieu": "khoang", "nguyen_van": whole,
            "tu_nguyen_van": tu, "den_nguyen_van": den}


def _run(cau, tg):
    _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr)
    if isinstance(m, dict):
        return (m.get("from"), m.get("to"))
    if isinstance(m, _kt.HoiLai):
        return ("HOILAI:%s" % getattr(m, "ly_do", None), None)
    return ("DROPPED", None)


# --- (a) E892 ko cases, real path, as before the move ------------------
_E892 = [
    ("a1 ko co nam: 2025nyun 7wol..9wol",
     "2025\ub144 7\uc6d4\ubd80\ud130 9\uc6d4\uae4c\uc9c0", "2025\ub144 7\uc6d4", "9\uc6d4",
     ("2025-07-01", "2025-09-30")),
    ("a2 ko khong nam: 7wol..9wol",
     "7\uc6d4\ubd80\ud130 9\uc6d4\uae4c\uc9c0", "7\uc6d4", "9\uc6d4",
     ("2026-07-01", "2026-09-30")),
    ("a3 ko co nam: 2025nyun 2wol..5wol",
     "2025\ub144 2\uc6d4\ubd80\ud130 5\uc6d4\uae4c\uc9c0", "2025\ub144 2\uc6d4", "5\uc6d4",
     ("2025-02-01", "2025-05-31")),
    ("a4 ko khong nam: 2wol..5wol",
     "2\uc6d4\ubd80\ud130 5\uc6d4\uae4c\uc9c0", "2\uc6d4", "5\uc6d4",
     ("2026-02-01", "2026-05-31")),
    ("a5 ko hai nam: 2024nyun 11wol..2025nyun 2wol",
     "2024\ub144 11\uc6d4\ubd80\ud130 2025\ub144 2\uc6d4\uae4c\uc9c0",
     "2024\ub144 11\uc6d4", "2025\ub144 2\uc6d4", ("2024-11-01", "2025-02-28")),
    ("a6 ko khong nam, ngay: 7wol 3il..9il",
     "7\uc6d4 3\uc77c\ubd80\ud130 9\uc77c\uae4c\uc9c0", "7\uc6d4 3\uc77c", "9\uc77c",
     ("HOILAI:khoang_la", None)),
]
for _name, _cau, _tu, _den, _exp in _E892:
    check(_name, _run(_cau, _khoang(_cau, _tu, _den)) == _exp,
          _run(_cau, _khoang(_cau, _tu, _den)))
check("a0 vi doi chung: tu 3/11 den 9/11",
      _run("san luong tu 3/11 den 9/11", _khoang("tu 3/11 den 9/11", "3/11", "9/11"))
      == ("2026-11-03", "2026-11-09"))
# --- (b) ontology key missing -> no crash, controlled change ----------
check("b0 markers load from ontology", _hc._year_suffix_markers() == ("\ub144",))
_SPLIT_Q = "2\uc6d4\ubd80\ud130 5\uc6d4\uae4c\uc9c0 2025\ub144 \uc0dd\uc0b0\ub7c9"
check("b1 split token-before-year with key",
      _hc._split_composed_endpoint("2\uc6d4 2025\ub144", _SPLIT_Q, _SPLIT_Q)
      == ("2\uc6d4", "2025\ub144", "thang_nguyen_van", None))
_E863_DEP = [
    ("b ko month: 2wol..5wol 2025nyun",
     "2\uc6d4\ubd80\ud130 5\uc6d4\uae4c\uc9c0 2025\ub144 \uc0dd\uc0b0\ub7c9",
     _khoang("2\uc6d4\ubd80\ud130 5\uc6d4\uae4c\uc9c0 2025\ub144",
             "2\uc6d4 2025\ub144", "5\uc6d4 2025\ub144")),
    ("b ko quarter: 1bungi..4bungi 2025nyun",
     "1\ubd84\uae30\ubd80\ud130 4\ubd84\uae30\uae4c\uc9c0 2025\ub144 \uc0dd\uc0b0\ub7c9",
     _khoang("1\ubd84\uae30\ubd80\ud130 4\ubd84\uae30\uae4c\uc9c0 2025\ub144",
             "1\ubd84\uae30 2025\ub144", "4\ubd84\uae30 2025\ub144")),
    ("b ko day: 2wol 3il..7il 2025nyun",
     "2\uc6d4 3\uc77c\ubd80\ud130 2\uc6d4 7\uc77c\uae4c\uc9c0 2025\ub144 \uc0dd\uc0b0\ub7c9",
     _khoang("2\uc6d4 3\uc77c\ubd80\ud130 2\uc6d4 7\uc77c\uae4c\uc9c0 2025\ub144",
             "2\uc6d4 3\uc77c 2025\ub144", "2\uc6d4 7\uc77c 2025\ub144")),
]
_VI_EN = [
    ("b vi control: tu 3/11 den 9/11",
     "san luong tu 3/11 den 9/11", _khoang("tu 3/11 den 9/11", "3/11", "9/11"),
     ("2026-11-03", "2026-11-09")),
    ("b vi month: thang 2..5 nam 2025",
     "san luong tu thang 2 den thang 5 nam 2025 cua line A",
     _khoang("tu thang 2 den thang 5 nam 2025", "thang 2 nam 2025", "thang 5 nam 2025"),
     ("2025-02-01", "2025-05-31")),
    ("b en month: February..May 2025",
     "output from February to May 2025 for line A",
     _khoang("from February to May 2025", "February 2025", "May 2025"),
     ("2025-02-01", "2025-05-31")),
]
_real_khung = _hc._khung_ontology


def _nokey():
    d = dict(_real_khung())
    d.pop("year_suffix_markers", None)
    return d


_hc._khung_ontology = _nokey
try:
    check("b2 markers empty when key missing", _hc._year_suffix_markers() == ())
    check("b3 split token-before-year without key",
          _hc._split_composed_endpoint("2\uc6d4 2025\ub144", _SPLIT_Q, _SPLIT_Q) is None)
    for _name, _cau, _tg in _E863_DEP:
        check(_name + " drops without key (asks back, never wrong)",
              _run(_cau, _tg) == ("DROPPED", None), _run(_cau, _tg))
    for _name, _cau, _tu, _den, _exp in _E892:
        check(_name + " unchanged without key",
              _run(_cau, _khoang(_cau, _tu, _den)) == _exp,
              _run(_cau, _khoang(_cau, _tu, _den)))
    for _name, _cau, _tg, _exp in _VI_EN:
        check(_name + " unchanged without key",
              _run(_cau, _tg) == _exp, _run(_cau, _tg))
finally:
    _hc._khung_ontology = _real_khung

# --- (c) no year-suffix literal / raw Hangul left in hieu_cau.py -------
_src = open(os.path.join(BACKEND, "app", "planner", "hieu_cau.py"),
            encoding="utf-8").read()
check("c1 no year-suffix escape in hieu_cau.py",
      "\\uB144" not in _src and "\\ub144" not in _src)
check("c2 no raw year-suffix char in hieu_cau.py", "\ub144" not in _src)

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
