# -*- coding: utf-8 -*-
"""This month / this quarter + last year (GS E508) and the _parse_truong

year-digit seam, in doi_moc and in layer 1 (time_expressions.find).

Law (GS E508): 'thang nay / quy nay + nam truoc | nam ngoai' (vi with or
without marks, en 'this month/this quarter last year', ko in both word
orders) is the SAME period last year, taken whole: Nov 2025 full month,
Q4 2025 full quarter. Only the -1 offset qualifies: the same deictic
period with this year / next year / the year before last keeps the old
ask-back behaviour. A week with a relative year ('tuan nay nam ngoai',
a numbered week last year) asks back 'khong_ro'. A digit already given
to the month or day is never re-read as the year ('thang 3 nam ngoai'
-> 2025-03, never year 0003), and a digit before a vi/en year word is a
month, day or count, never the year ('3 nam truoc' -> 2023 by the
counted-year path, never year 0003).

Today is fixed at 2026-11-17; loai_so 'san_xuat'. Expectations are
hand-written from the law above. No LLM, no MES, no DB, no network.
Hangul is written as unicode escapes.

Run: cd Backend && python3 tests/test_thang_nay_nam_truoc_doi_moc.py
"""
import os
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)

from app.planner import time_expressions as te  # noqa: E402
from app.planner.kieu_thoi_gian import HoiLai, _parse_truong, doi_moc  # noqa: E402

VN = timezone(timedelta(hours=7))
HN = date(2026, 11, 17)
BG = datetime(2026, 11, 17, 10, 0, tzinfo=VN)
LOAI = "san_xuat"

NOV25 = ("2025-11-01", "2025-11-30")
Q4_25 = ("2025-10-01", "2025-12-31")
MAR25 = ("2025-03-01", "2025-03-31")

KO_LAST = "\uc791\ub144"
KO_THIS_MONTH = "\uc774\ubc88 \ub2ec"
KO_THIS_QUARTER = "\uc774\ubc88 \ubd84\uae30"
KO_MONTH = "\uc6d4"

FAILURES = []
COUNTS = {}


def _note(group, ok, label, detail=""):
    a, b = COUNTS.get(group, (0, 0))
    COUNTS[group] = (a + (1 if ok else 0), b + 1)
    if not ok:
        FAILURES.append("%s %s: %s" % (group, label, detail))
        print("SAI %s %s: %s" % (group, label, detail))


def check_find(group, label, phrase, want):
    f = te.find(phrase, HN)
    got = (f["from"], f["to"]) if f else None
    _note(group, got == want, label, "got %s want %s" % (got, want))


def check_find_hoilai(group, label, phrase):
    f = te.find(phrase, HN)
    hs = te.hieu_thoi_gian(phrase, HN)
    ok = f is None and any(x.get("loai") == "hoi_lai" for x in hs)
    _note(group, ok, label, "find=%s hieu=%s" % (f, hs))


def nt(nv, thang=None, nam=None, ngay=None):
    f = {"kieu": "ngay_ten", "nguyen_van": nv}
    if ngay is not None:
        f["ngay_nguyen_van"] = ngay
    if thang is not None:
        f["thang_nguyen_van"] = thang
    if nam is not None:
        f["nam_nguyen_van"] = nam
    return f


def ky(nv, don_vi, vi_tri="nay"):
    return {"kieu": "ky_lich", "nguyen_van": nv, "don_vi": don_vi, "vi_tri": vi_tri}


def check_range(group, label, frame, want):
    r = doi_moc(frame, HN, BG, LOAI)
    if isinstance(r, HoiLai):
        _note(group, False, label, "HoiLai %s, want %s" % (r.ly_do, want))
        return
    got = (str(r.get("from")), str(r.get("to")))
    _note(group, got == want, label, "got %s want %s" % (got, want))


def check_hoilai(group, label, frame, want_reason=None):
    r = doi_moc(frame, HN, BG, LOAI)
    ok = isinstance(r, HoiLai) and (want_reason is None or r.ly_do == want_reason)
    _note(group, ok, label, "got %r want HoiLai %s" % (r, want_reason))


def check_parse(group, label, text, want, vai=None):
    got = _parse_truong(text, vai)
    _note(group, got == want, label, "got %s want %s" % (got, want))


def main():
    # ---- A: layer 1, E508 deictic period + last year, vi/en/ko ----
    for label, phrase in (
            ("vi thang truoc", "th\u00e1ng n\u00e0y n\u0103m tr\u01b0\u1edbc"),
            ("vi thang ngoai", "thang nay nam ngoai"),
            ("vi thang no marks", "thang nay nam truoc"),
            ("en month", "this month last year"),
            ("en month reversed", "last year this month"),
            ("ko month year first", KO_LAST + " " + KO_THIS_MONTH),
            ("ko month year last", KO_THIS_MONTH + " " + KO_LAST)):
        check_find("A", label, phrase, NOV25)
    for label, phrase in (
            ("vi quy truoc", "qu\u00fd n\u00e0y n\u0103m tr\u01b0\u1edbc"),
            ("vi quy ngoai", "quy nay nam ngoai"),
            ("en quarter", "this quarter last year"),
            ("en quarter reversed", "last year this quarter"),
            ("ko quarter year first", KO_LAST + " " + KO_THIS_QUARTER),
            ("ko quarter year last", KO_THIS_QUARTER + " " + KO_LAST)):
        check_find("A", label, phrase, Q4_25)

    # ---- B: doi_moc ngay_ten, split fields and whole phrase ----
    check_range("B", "split vi thang", nt("th\u00e1ng n\u00e0y n\u0103m tr\u01b0\u1edbc", "th\u00e1ng n\u00e0y", "n\u0103m tr\u01b0\u1edbc"), NOV25)
    check_range("B", "whole vi thang", nt("thang nay nam ngoai"), NOV25)
    check_range("B", "whole en month", nt("this month last year"), NOV25)
    check_range("B", "whole ko month", nt(KO_LAST + " " + KO_THIS_MONTH), NOV25)
    check_range("B", "whole vi quy", nt("quy nay nam truoc"), Q4_25)
    check_range("B", "whole en quarter", nt("this quarter last year"), Q4_25)
    check_range("B", "whole ko quarter", nt(KO_THIS_QUARTER + " " + KO_LAST), Q4_25)

    # ---- C: doi_moc ky_lich ----
    check_range("C", "ky thang", ky("thang nay nam truoc", "thang"), NOV25)
    check_range("C", "ky quy", ky("quy nay nam truoc", "quy"), Q4_25)
    check_range("C", "ky en month", ky("this month last year", "thang"), NOV25)
    check_range("C", "ky en quarter", ky("this quarter last year", "quy"), Q4_25)

    # ---- D: controls, offset other than -1 and weeks ----
    for label, phrase in (("thang + nam nay", "thang nay nam nay"),
                          ("thang + nam sau", "thang nay nam sau"),
                          ("thang + nam kia", "thang nay nam kia"),
                          ("quy + nam sau", "quy nay nam sau"),
                          ("quy + nam truoc nua", "quy nay nam truoc nua"),
                          ("en month next year", "this month next year")):
        check_find_hoilai("D", "find " + label, phrase)
        check_hoilai("D", "ngay_ten " + label, nt(phrase))
    for label, phrase, dv in (("tuan nay nam ngoai", "tuan nay nam ngoai", "tuan"),
                              ("tuan 3 nam ngoai", "tuan 3 nam ngoai", "tuan"),
                              ("this week last year", "this week last year", "tuan")):
        check_find_hoilai("D", "find " + label, phrase)
        check_hoilai("D", "ngay_ten " + label, nt(phrase), "khong_ro")
        check_hoilai("D", "ky_lich " + label, ky(phrase, dv), "khong_ro")
    check_range("D", "control thang nay alone", ky("thang nay", "thang"), ("2026-11-01", "2026-11-17"))
    check_range("D", "control nam truoc alone", ky("nam truoc", "nam", "truoc"), ("2025-01-01", "2025-12-31"))

    # ---- E: numbered periods with a relative year (the seam cases) ----
    check_range("E", "thang 3 split", nt("th\u00e1ng 3 n\u0103m ngo\u00e1i", "th\u00e1ng 3", "n\u0103m ngo\u00e1i"), MAR25)
    check_range("E", "thang 3 whole", nt("thang 3 nam ngoai"), MAR25)
    check_range("E", "quy 4 whole", nt("quy 4 nam truoc"), Q4_25)
    check_range("E", "thang 11", nt("thang 11 nam truoc", "thang 11", "nam truoc"), NOV25)
    check_range("E", "thang 3 nam 2025", nt("thang 3 nam 2025", "thang 3", "nam 2025"), MAR25)
    check_range("E", "thang 3 nam nay", nt("thang 3 nam nay", "thang 3", "nam nay"), ("2026-03-01", "2026-03-31"))
    check_range("E", "March last year", nt("March last year", "March", "last year"), MAR25)
    check_range("E", "ko 3 month last year", nt(KO_LAST + " 3" + KO_MONTH), MAR25)
    check_range("E", "ngay 5 thang 3 nam ngoai", nt("ngay 5 thang 3 nam ngoai", "thang 3", "nam ngoai", "ngay 5"), ("2025-03-05", "2025-03-05"))
    check_range("E", "3 nam truoc counted", nt("3 nam truoc", None, "3 nam truoc"), ("2023-01-01", "2023-12-31"))
    check_range("E", "ky quy 4 nam truoc", ky("quy 4 nam truoc", "quy", "truoc"), Q4_25)

    # ---- F: _parse_truong directly, no year 000N ----
    check_parse("F", "thang 3 nam ngoai", "thang 3 nam ngoai", {"thang": 3})
    check_parse("F", "3 nam truoc", "3 nam truoc", {})
    check_parse("F", "quy 4 nam truoc", "quy 4 nam truoc", {})
    check_parse("F", "thang 11 nam truoc", "thang 11 nam truoc", {"thang": 11})
    check_parse("F", "ngay 5 thang 3 nam ngoai", "ngay 5 thang 3 nam ngoai", {"ngay": 5, "thang": 3})
    check_parse("F", "March last year", "March last year", {"thang": 3})
    check_parse("F", "thang 3 nam 2025", "thang 3 nam 2025", {"thang": 3, "nam": 2025})
    check_parse("F", "nam 2025 field", "nam 2025", {"nam": 2025}, vai="nam")
    check_parse("F", "ko year month", "2025\ub144 3\uc6d4", {"nam": 2025, "thang": 3})
    check_parse("F", "3 thang digit first", "3 thang", {"thang": 3})

    total_ok = sum(v[0] for v in COUNTS.values())
    total = sum(v[1] for v in COUNTS.values())
    for g in sorted(COUNTS):
        ok, n = COUNTS[g]
        print("%s: %d/%d ok" % (g, ok, n))
    print("TOTAL: %d/%d ok, %d FAIL" % (total_ok, total, len(FAILURES)))
    print("%s - %d loi / %d ca" % ("DAT" if not FAILURES else "HONG", len(FAILURES), total))
    sys.exit(1 if FAILURES else 0)


if __name__ == "__main__":
    main()
