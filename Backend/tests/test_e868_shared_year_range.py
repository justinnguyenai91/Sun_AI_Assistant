# -*- coding: utf-8 -*-
"""KHOAN-E868 (GS E868): one shared year across a khoang span.

(a) Exactly one year phrase in the span, before (KO) or after (VI/EN)
the period tokens, applies to BOTH endpoints: KO '2025nyun 2wol .. 5wol'
used to answer 2025-02-01..2026-05-31 (the end guessed 2026 through
_suy_nam_thieu); it must answer 2025-02-01..2025-05-31.
(b) Two year phrases keep their own years each.
(c) [V2, GS E876, replaces the V1 ask-back] No year phrase at all
keeps the production behaviour: a consecutive khoang defaults to
the current year (2026 here, today fixed at 2026-11-20). Disjoint
months without a year still ask back, but that is the E856
listed-periods path, not a khoang span. One flat exception: a bare
English 'May' endpoint cannot be parsed by the adapter, so that
case still asks back with HoiLai khoang_la (pre-existing adapter
limit, adapter is read-only for this lane).
Real path, no LLM / MES / DB / Redis: ticket dict ->
ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung -> doi_moc, today
fixed at 2026-11-20. Hangul here is written as \\u escapes.

Run: python tests/test_e868_shared_year_range.py (from Backend, python3).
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


from app.planner import hieu_cau as _hc  # noqa: E402
from app.planner import kieu_thoi_gian as _kt  # noqa: E402
from app.planner import ticket_adapter as _ta  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

_HN = _dt.date(2026, 11, 20)
_BG = _dt.datetime(2026, 11, 20, 10, 0, tzinfo=_dt.timezone.utc)


def _ticket(tg):
    return {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["san_luong"],
            "thoi_gian": tg}


def _via_kh(cau, tk):
    leg = _ta.to_legacy_obj(copy.deepcopy(tk), question=cau)
    kh = kiem_khung(leg, cau, {})
    if not isinstance(kh, dict):
        return None, None
    return kh, kh.get("thoi_gian")


def _via_kh_direct(cau, frame):
    dummy = _ticket({"kieu": "khoang", "nguyen_van": "tu thang 2 den thang 5 nam 2025",
                     "tu_nguyen_van": "thang 2 nam 2025",
                     "den_nguyen_van": "thang 5 nam 2025"})
    leg = _ta.to_legacy_obj(copy.deepcopy(dummy),
                            question="san luong tu thang 2 den thang 5 nam 2025")
    leg["khung"]["thoi_gian"] = frame
    kh = kiem_khung(leg, cau, {})
    if not isinstance(kh, dict):
        return None, None
    return kh, kh.get("thoi_gian")


def _moc(fr):
    return _kt.doi_moc(fr, _HN, _BG, "san_xuat") if isinstance(fr, dict) else None


def _khoang(whole, tu, den):
    return {"kieu": "khoang", "nguyen_van": whole,
            "tu_nguyen_van": tu, "den_nguyen_van": den}


def _sub(nv, thang=None, ngay=None, nam=None):
    d = {"kieu": "ngay_ten", "nguyen_van": nv}
    if thang is not None:
        d["thang_nguyen_van"] = thang
    if ngay is not None:
        d["ngay_nguyen_van"] = ngay
    if nam is not None:
        d["nam_nguyen_van"] = nam
    return d


def _khoang_sub(whole, tu, den):
    return {"kieu": "khoang", "nguyen_van": whole, "tu": tu, "den": den}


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


def _range_is(name, cau, tg, frm, to):
    _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr)
    check(name, isinstance(fr, dict) and fr.get("kieu") == "khoang"
          and isinstance(m, dict) and (m.get("from"), m.get("to")) == (frm, to)
          and _no_composed(fr, cau), (fr, m))


def _range_is_direct(name, cau, frame, frm, to):
    _kh, fr = _via_kh_direct(cau, frame)
    m = _moc(fr)
    check(name, isinstance(fr, dict) and fr.get("kieu") == "khoang"
          and isinstance(m, dict) and (m.get("from"), m.get("to")) == (frm, to)
          and _no_composed(fr, cau), (fr, m))


def _rejected_direct(name, cau, frame):
    _kh, fr = _via_kh_direct(cau, frame)
    m = _moc(fr)
    check(name, not (isinstance(fr, dict) and fr.get("kieu") == "khoang"
                     and isinstance(m, dict)), (fr, m))


def _khoang_la(name, cau, tg):
    # Production outcome when the adapter cannot parse one endpoint at
    # all: the khoang frame is kept (not dropped to khong_ro) and doi_moc
    # asks back with HoiLai khoang_la. Pins the pre-existing adapter
    # limit, not a year rule.
    _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr)
    check(name, isinstance(fr, dict) and fr.get("kieu") == "khoang"
          and isinstance(m, _kt.HoiLai) and getattr(m, "ly_do", None) == "khoang_la", (fr, m))


# --- (a) one year before the tokens: the end inherits it -------------
_range_is("a ko flat: 2025nyun 2wol..5wol",
          "2025\ub144 2\uc6d4\ubd80\ud130 5\uc6d4\uae4c\uc9c0",
          _khoang("2025\ub144 2\uc6d4\ubd80\ud130 5\uc6d4\uae4c\uc9c0", "2025\ub144 2\uc6d4", "5\uc6d4"),
          "2025-02-01", "2025-05-31")
_range_is("a vi flat: both endpoints composed (E863 guard)",
          "san luong tu thang 2 den thang 5 nam 2025",
          _khoang("tu thang 2 den thang 5 nam 2025", "thang 2 nam 2025", "thang 5 nam 2025"),
          "2025-02-01", "2025-05-31")
_range_is("a en flat: both endpoints composed (E863 guard)",
          "output from February to May 2025",
          _khoang("from February to May 2025", "February 2025", "May 2025"),
          "2025-02-01", "2025-05-31")
_range_is_direct("a ko direct: year on tu only",
          "2025\ub144 2\uc6d4\ubd80\ud130 5\uc6d4\uae4c\uc9c0",
          _khoang_sub("2025\ub144 2\uc6d4\ubd80\ud130 5\uc6d4\uae4c\uc9c0",
                      _sub("2025\ub144 2\uc6d4", "2025\ub144 2\uc6d4"), _sub("5\uc6d4", "5\uc6d4")),
          "2025-02-01", "2025-05-31")

# --- (b) one year after the tokens: the start inherits it ------------
_range_is("b ko flat: year on den only",
          "2\uc6d4\ubd80\ud130 2025\ub144 5\uc6d4\uae4c\uc9c0",
          _khoang("2\uc6d4\ubd80\ud130 2025\ub144 5\uc6d4\uae4c\uc9c0", "2\uc6d4", "2025\ub144 5\uc6d4"),
          "2025-02-01", "2025-05-31")
_range_is_direct("b vi direct: year on den only",
          "san luong tu thang 2 den thang 5 nam 2025",
          _khoang_sub("tu thang 2 den thang 5 nam 2025",
                      _sub("thang 2", "thang 2"),
                      _sub("thang 5 nam 2025", "thang 5 nam 2025", None, "nam 2025")),
          "2025-02-01", "2025-05-31")
_range_is_direct("b en direct: year on den only",
          "output from February to May 2025",
          _khoang_sub("from February to May 2025",
                      _sub("February", "February"),
                      _sub("May 2025", "May 2025", None, "2025")),
          "2025-02-01", "2025-05-31")
_range_is_direct("b day direct: Feb 3 .. May 7, year on den only",
          "san luong tu ngay 3 thang 2 den ngay 7 thang 5 nam 2025",
          _khoang_sub("tu ngay 3 thang 2 den ngay 7 thang 5 nam 2025",
                      _sub("ngay 3 thang 2", "thang 2", "ngay 3"),
                      _sub("ngay 7 thang 5 nam 2025", "thang 5", "ngay 7", "nam 2025")),
          "2025-02-03", "2025-05-07")
# NOTE: a flat quarter borrower ('quy 3' with the year only on 'quy 1')
# is NOT covered: its quarter reads from the composed nguyen_van text,
# so a built sub-frame would resolve as the whole year (wrong); it stays
# flat and asks back, as before. Quarter sharing needs the quarter+year
# reading, which lives outside hieu_cau.py.
_range_is("b en flat: February 2025 .. May, year on tu only",
          "output from February 2025 to May",
          _khoang("from February 2025 to May", "February 2025", "May"),
          "2025-02-01", "2025-05-31")

# --- (c) two years: each endpoint keeps its own -----------------------
_range_is("c vi flat: Nov 2024 .. Feb 2025",
          "san luong tu thang 11 nam 2024 den thang 2 nam 2025",
          _khoang("tu thang 11 nam 2024 den thang 2 nam 2025", "thang 11 nam 2024", "thang 2 nam 2025"),
          "2024-11-01", "2025-02-28")
_range_is("c ko flat: 2024nyun 11wol .. 2025nyun 2wol",
          "2024\ub144 11\uc6d4\ubd80\ud130 2025\ub144 2\uc6d4\uae4c\uc9c0",
          _khoang("2024\ub144 11\uc6d4\ubd80\ud130 2025\ub144 2\uc6d4\uae4c\uc9c0", "2024\ub144 11\uc6d4", "2025\ub144 2\uc6d4"),
          "2024-11-01", "2025-02-28")
_range_is_direct("c vi direct: same year twice, each keeps its own",
          "san luong tu thang 2 den thang 5 nam 2025",
          _khoang_sub("tu thang 2 den thang 5 nam 2025",
                      _sub("thang 2 nam 2025", "thang 2", None, "nam 2025"),
                      _sub("thang 5 nam 2025", "thang 5", None, "nam 2025")),
          "2025-02-01", "2025-05-31")
_range_is_direct("c quarter direct: Q1 2025 .. Q3 2025 (E863 guard)",
          "san luong tu quy 1 den quy 3 nam 2025",
          _khoang_sub("tu quy 1 den quy 3 nam 2025",
                      _sub("quy 1 nam 2025"), _sub("quy 3 nam 2025")),
          "2025-01-01", "2025-09-30")

# --- (d) no year at all (V2, GS E876): keep production behaviour ---
# A consecutive khoang defaults to the current year (2026, today fixed
# at 2026-11-20). Only the bare-'May' flat case asks back, with
# HoiLai khoang_la, because the adapter cannot parse that endpoint.
_range_is("d vi flat: Feb..May, no year -> current year",
          "san luong tu thang 2 den thang 5",
          _khoang("tu thang 2 den thang 5", "thang 2", "thang 5"),
          "2026-02-01", "2026-05-31")
_khoang_la("d en flat: February..May, no year (bare May unparsed)",
          "output from February to May",
          _khoang("from February to May", "February", "May"))
_range_is("d ko flat: 2wol..5wol, no year -> current year",
          "2\uc6d4\ubd80\ud130 5\uc6d4\uae4c\uc9c0",
          _khoang("2\uc6d4\ubd80\ud130 5\uc6d4\uae4c\uc9c0", "2\uc6d4", "5\uc6d4"),
          "2026-02-01", "2026-05-31")
_range_is_direct("d vi direct: Feb..May, no year -> current year",
          "san luong tu thang 2 den thang 5",
          _khoang_sub("tu thang 2 den thang 5",
                      _sub("thang 2", "thang 2"), _sub("thang 5", "thang 5")),
          "2026-02-01", "2026-05-31")
_range_is_direct("d ko direct: 2wol..5wol, no year -> current year",
          "2\uc6d4\ubd80\ud130 5\uc6d4\uae4c\uc9c0",
          _khoang_sub("2\uc6d4\ubd80\ud130 5\uc6d4\uae4c\uc9c0",
                      _sub("2\uc6d4", "2\uc6d4"), _sub("5\uc6d4", "5\uc6d4")),
          "2026-02-01", "2026-05-31")

# --- (e) guards ---------------------------------------------------------
_range_is("e guard: last week..this week still works",
          "san luong tu tuan truoc den tuan nay",
          _khoang("tu tuan truoc den tuan nay", "tuan truoc", "tuan nay"),
          "2026-11-09", "2026-11-20")
_rejected_direct("e reversed shared range: May..Feb 2025 is never answered",
          "san luong tu thang 5 den thang 2 nam 2025",
          _khoang_sub("tu thang 5 den thang 2 nam 2025",
                      _sub("thang 5", "thang 5"),
                      _sub("thang 2 nam 2025", "thang 2", None, "nam 2025")))

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))
