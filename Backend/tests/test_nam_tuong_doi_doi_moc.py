# -*- coding: utf-8 -*-
"""Relative year in doi_moc (KHOAN-NAM-TUONG-DOI-SUA-V1, M3).

Pins the law from the KHOANH round (KHOAN-NAM-TUONG-DOI-KHOANH-V1,
section 5) for frames whose year is named relatively, in the year field
(nam_nguyen_van) or in the whole phrase (nguyen_van), vi/en/ko:
last/this/next/year-before-last and the digit-counted 'N years before'
resolve to today.year + offset; the offset source is layer 1
(time_expressions). A year already absolute (>= 1000) is never shifted
and the month/count digit in front of the year word is never read as
the year (the base bug: 'thang 3 nam ngoai' -> year 0003, '2 nam truoc'
-> year 0002). A count written in words ('hai nam truoc', 'two years
ago') and an unreadable year phrase ('nam do') ask back with the new
reason 'nam_tuong_doi_la' instead of guessing. '29/2 last year' asks
back 'ngay_ten_la' (2025 is not a leap year), never year 0003. A future
calendar year frame (ky_lich don_vi=nam, vi_tri sau) uses the existing
HoiLai 'tuong_lai' mechanism. V2: a word before the year unit is a
 count only when it is a number word from the shared list (tu_dem_nam
 in thoi_gian_ghep.yaml, past markers likewise from dau_quay_lui_nam);
 a preposition or demonstrative ('cua', 'nay', 'ky', 'the') is not a
 count and the phrase falls through to the fixed forms (group H).
 'thang nay nam truoc' is GS E508: this month last year = Nov 2025
 whole (see test_thang_nay_nam_truoc_doi_moc.py). An open period ('thang 11 nam nay') is
cut at today under cat_ky_mo; a future month of this year is not cut.

Today is fixed at 2026-11-17; loai_so 'san_xuat' (cat_ky_mo True).
Expectations are hand-written from the KHOANH section-5 table. Only
doi_moc is called: no LLM, no MES, no DB, no network. Hangul is written
as unicode escapes.

Run: cd Backend && python3 tests/test_nam_tuong_doi_doi_moc.py
"""
import calendar as _cal
import os
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)

from app.planner.kieu_thoi_gian import HoiLai, doi_moc  # noqa: E402

VN = timezone(timedelta(hours=7))
HN = date(2026, 11, 17)
BG = datetime(2026, 11, 17, 10, 0, tzinfo=VN)
LOAI = "san_xuat"

KO_LAST = "\uc791\ub144"
KO_THIS = "\uc62c\ud574"
KO_NEXT = "\ub0b4\ub144"
KO_BEFORE_LAST = "\uc7ac\uc791\ub144"
KO_MONTH = "\uc6d4"
KO_DAY = "\uc77c"

FAILURES = []
COUNTS = {}


def _note(group, ok, label, detail=""):
    a, b = COUNTS.get(group, (0, 0))
    COUNTS[group] = (a + (1 if ok else 0), b + 1)
    if not ok:
        FAILURES.append("%s %s: %s" % (group, label, detail))
        print("SAI %s %s: %s" % (group, label, detail))


def nt(nv, thang=None, nam=None, ngay=None):
    f = {"kieu": "ngay_ten", "nguyen_van": nv}
    if ngay is not None:
        f["ngay_nguyen_van"] = ngay
    if thang is not None:
        f["thang_nguyen_van"] = thang
    if nam is not None:
        f["nam_nguyen_van"] = nam
    return f


def check_range(group, label, frame, want):
    r = doi_moc(frame, HN, BG, LOAI)
    if isinstance(r, HoiLai):
        _note(group, False, label, "HoiLai %s, want %s" % (r.ly_do, want))
        return
    got = (str(r.get("from")), str(r.get("to")))
    _note(group, got == want, label, "got %s want %s" % (got, want))


def check_hoilai(group, label, frame, want_reason):
    r = doi_moc(frame, HN, BG, LOAI)
    if not isinstance(r, HoiLai):
        _note(group, False, label, "got range %s..%s, want HoiLai %s"
              % (r.get("from"), r.get("to"), want_reason))
        return
    _note(group, r.ly_do == want_reason, label,
          "got HoiLai %s want %s" % (r.ly_do, want_reason))


def m(y, mo):
    return ("%04d-%02d-01" % (y, mo), "%04d-%02d-%02d" % (y, mo, _cal.monthrange(y, mo)[1]))


def main():
    # ---- A: ngay_ten, month only, relative year in the year field ----
    check_range("A", "vi ngoai", nt("th\u00e1ng 3 n\u0103m ngo\u00e1i", "th\u00e1ng 3", "n\u0103m ngo\u00e1i"), m(2025, 3))
    check_range("A", "vi truoc", nt("th\u00e1ng 3 n\u0103m tr\u01b0\u1edbc", "th\u00e1ng 3", "n\u0103m tr\u01b0\u1edbc"), m(2025, 3))
    check_range("A", "vi nay", nt("th\u00e1ng 3 n\u0103m nay", "th\u00e1ng 3", "n\u0103m nay"), m(2026, 3))
    check_range("A", "vi sau", nt("th\u00e1ng 3 n\u0103m sau", "th\u00e1ng 3", "n\u0103m sau"), m(2027, 3))
    check_range("A", "vi kia", nt("th\u00e1ng 3 n\u0103m kia", "th\u00e1ng 3", "n\u0103m kia"), m(2024, 3))
    check_range("A", "vi truoc nua", nt("th\u00e1ng 3 n\u0103m tr\u01b0\u1edbc n\u1eefa", "th\u00e1ng 3", "n\u0103m tr\u01b0\u1edbc n\u1eefa"), m(2024, 3))
    check_range("A", "vi 2 nam truoc (digit)", nt("th\u00e1ng 8 2 n\u0103m tr\u01b0\u1edbc", "th\u00e1ng 8", "2 n\u0103m tr\u01b0\u1edbc"), m(2024, 8))
    check_range("A", "vi 2 nam truoc thang 3", nt("th\u00e1ng 3 2 n\u0103m tr\u01b0\u1edbc", "th\u00e1ng 3", "2 n\u0103m tr\u01b0\u1edbc"), m(2024, 3))
    check_range("A", "en last", nt("March last year", "March", "last year"), m(2025, 3))
    check_range("A", "en this", nt("March this year", "March", "this year"), m(2026, 3))
    check_range("A", "en next", nt("March next year", "March", "next year"), m(2027, 3))
    check_range("A", "en before last", nt("March year before last", "March", "year before last"), m(2024, 3))
    check_range("A", "en 2 years ago (digit)", nt("March 2 years ago", "March", "2 years ago"), m(2024, 3))
    check_range("A", "ko last", nt(KO_LAST + " 3" + KO_MONTH, "3" + KO_MONTH, KO_LAST), m(2025, 3))
    check_range("A", "ko this", nt(KO_THIS + " 3" + KO_MONTH, "3" + KO_MONTH, KO_THIS), m(2026, 3))
    check_range("A", "ko next", nt(KO_NEXT + " 3" + KO_MONTH, "3" + KO_MONTH, KO_NEXT), m(2027, 3))
    check_range("A", "ko before last", nt(KO_BEFORE_LAST + " 3" + KO_MONTH, "3" + KO_MONTH, KO_BEFORE_LAST), m(2024, 3))

    # ---- B: ngay_ten, day + month ----
    check_range("B", "vi last", nt("ng\u00e0y 5 th\u00e1ng 3 n\u0103m ngo\u00e1i", "th\u00e1ng 3", "n\u0103m ngo\u00e1i", "ng\u00e0y 5"), ("2025-03-05", "2025-03-05"))
    check_range("B", "en last", nt("5 March last year", "March", "last year", "5"), ("2025-03-05", "2025-03-05"))
    check_range("B", "ko last", nt(KO_LAST + " 3" + KO_MONTH + " 5" + KO_DAY, "3" + KO_MONTH, KO_LAST, "5" + KO_DAY), ("2025-03-05", "2025-03-05"))
    check_range("B", "ko next", nt(KO_NEXT + " 3" + KO_MONTH + " 5" + KO_DAY, "3" + KO_MONTH, KO_NEXT, "5" + KO_DAY), ("2027-03-05", "2027-03-05"))

    # ---- C: ky_lich with a named month in nguyen_van only ----
    check_range("C", "kl vi last", {"kieu": "ky_lich", "nguyen_van": "th\u00e1ng 3 n\u0103m ngo\u00e1i", "don_vi": "thang", "vi_tri": "truoc"}, m(2025, 3))
    check_range("C", "kl en last", {"kieu": "ky_lich", "nguyen_van": "March last year", "don_vi": "thang", "vi_tri": "truoc"}, m(2025, 3))
    check_range("C", "kl ko last", {"kieu": "ky_lich", "nguyen_van": KO_LAST + " 3" + KO_MONTH, "don_vi": "thang", "vi_tri": "truoc"}, m(2025, 3))

    # ---- D: khoang / tu_moc_den_nay through ngay_ten subframes ----
    sub_last = nt("th\u00e1ng 3 n\u0103m ngo\u00e1i", "th\u00e1ng 3", "n\u0103m ngo\u00e1i")
    sub_this = nt("th\u00e1ng 3 n\u0103m nay", "th\u00e1ng 3", "n\u0103m nay")
    check_range("D", "khoang last->this", {"kieu": "khoang", "tu": sub_last, "den": sub_this}, ("2025-03-01", "2026-03-31"))
    check_range("D", "tu_moc last", {"kieu": "tu_moc_den_nay", "moc": sub_last}, ("2025-03-01", "2026-11-17"))

    # ---- E: open-period cut + controls that must not move ----
    check_range("E", "open month cut", nt("th\u00e1ng 11 n\u0103m nay", "th\u00e1ng 11", "n\u0103m nay"), ("2026-11-01", "2026-11-17"))
    check_range("E", "future month not cut", nt("th\u00e1ng 12 n\u0103m nay", "th\u00e1ng 12", "n\u0103m nay"), m(2026, 12))
    check_range("E", "control absolute 2025", nt("th\u00e1ng 3 n\u0103m 2025", "th\u00e1ng 3", "n\u0103m 2025"), m(2025, 3))
    check_range("E", "control absolute 2027", nt("th\u00e1ng 3 n\u0103m 2027", "th\u00e1ng 3", "n\u0103m 2027"), m(2027, 3))
    check_range("E", "control no year", nt("th\u00e1ng 3", "th\u00e1ng 3", ""), m(2026, 3))
    check_range("E", "control ky_lich year truoc", {"kieu": "ky_lich", "nguyen_van": "n\u0103m tr\u01b0\u1edbc", "don_vi": "nam", "vi_tri": "truoc"}, ("2025-01-01", "2025-12-31"))
    check_range("E", "control ky_lich year truoc nua", {"kieu": "ky_lich", "nguyen_van": "n\u0103m kia", "don_vi": "nam", "vi_tri": "truoc_nua"}, ("2024-01-01", "2024-12-31"))

    check_range("E", "abs only in nguyen_van", nt("th\u00e1ng 3 n\u0103m 2027 n\u0103m tr\u01b0\u1edbc", "th\u00e1ng 3", "n\u0103m tr\u01b0\u1edbc"), m(2027, 3))

    # ---- F: ask-back cases ----
    check_hoilai("F", "nam do", nt("th\u00e1ng 3 n\u0103m \u0111\u00f3", "th\u00e1ng 3", "n\u0103m \u0111\u00f3"), "nam_tuong_doi_la")
    check_hoilai("F", "word count vi", nt("th\u00e1ng 3 hai n\u0103m tr\u01b0\u1edbc", "th\u00e1ng 3", "hai n\u0103m tr\u01b0\u1edbc"), "nam_tuong_doi_la")
    check_hoilai("F", "word count en", nt("March two years ago", "March", "two years ago"), "nam_tuong_doi_la")
    check_hoilai("F", "29/2 last year", nt("ng\u00e0y 29 th\u00e1ng 2 n\u0103m ngo\u00e1i", "th\u00e1ng 2", "n\u0103m ngo\u00e1i", "ng\u00e0y 29"), "ngay_ten_la")
    check_hoilai("F", "ky_lich year sau is future", {"kieu": "ky_lich", "nguyen_van": "n\u0103m sau", "don_vi": "nam", "vi_tri": "sau"}, "tuong_lai")

    # ---- G: ngay_ten with the phrase only in nguyen_van ----
    check_range("G", "phrase only vi last", nt("th\u00e1ng 3 n\u0103m ngo\u00e1i"), m(2025, 3))
    check_range("G", "phrase only en next", nt("March next year"), m(2027, 3))
    check_range("G", "phrase only ko last", nt(KO_LAST + " 3" + KO_MONTH), m(2025, 3))
    check_range("G", "phrase only vi counted", nt("th\u00e1ng 8 2 n\u0103m tr\u01b0\u1edbc"), m(2024, 8))

    # ---- H: a non-count word before the year unit is not a count (V2) ----
    check_range("H", "vi cua", nt("th\u00e1ng 3 c\u1ee7a n\u0103m tr\u01b0\u1edbc", "th\u00e1ng 3", "n\u0103m tr\u01b0\u1edbc"), m(2025, 3))
    check_range("H", "vi thang nay", nt("th\u00e1ng n\u00e0y n\u0103m tr\u01b0\u1edbc", "th\u00e1ng n\u00e0y", "n\u0103m tr\u01b0\u1edbc"), ("2025-11-01", "2025-11-30"))  # GS E508: this month + last year = Nov 2025 whole (was year-frame 2025)
    check_range("H", "vi cung ky (ngay_ten path)", nt("c\u00f9ng k\u1ef3 n\u0103m tr\u01b0\u1edbc"), ("2025-01-01", "2025-12-31"))
    check_range("H", "en the year before", nt("March of the year before", "March", "the year before"), m(2025, 3))
    check_hoilai("H", "control hai", nt("th\u00e1ng 3 hai n\u0103m tr\u01b0\u1edbc", "th\u00e1ng 3", "hai n\u0103m tr\u01b0\u1edbc"), "nam_tuong_doi_la")
    check_hoilai("H", "control two", nt("March two years ago", "March", "two years ago"), "nam_tuong_doi_la")
    check_hoilai("H", "control ko", nt("\ub450 \ud574 \uc804 3\uc6d4", "3\uc6d4", "\ub450 \ud574 \uc804"), "nam_tuong_doi_la")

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
