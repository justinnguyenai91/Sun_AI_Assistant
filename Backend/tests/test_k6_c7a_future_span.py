# -*- coding: utf-8 -*-
"""KHOAN-K6-C7A (GS E552): a whole future calendar period carries its span.

doi_moc on a ky_lich frame with vi_tri sau/sau_nua must return
HoiLai("tuong_lai") whose tham_so is {"from": ISO, "to": ISO} of the
whole period, so the caller can name the period (e.g. next year is
2027-01-01..2027-12-31). Before the fix the HoiLai had no span.

Only doi_moc is called, with hand-written frames; the verbatim phrase
is only the frame's own nguyen_van. Fixed day D = 2026-11-13 (Friday):
this week is Mon 2026-11-09 .. Sun 2026-11-15, next week is
Mon 2026-11-16 .. Sun 2026-11-22.

Reverse pins: a past period still resolves to its range (no HoiLai),
and an intraday hour still ahead today still raises HoiLai("tuong_lai")
with an empty tham_so, as before.

Run: cd Backend && python3 tests/test_k6_c7a_future_span.py
"""
import os
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)

from app.planner import kieu_thoi_gian as KT  # noqa: E402

VN = timezone(timedelta(hours=7))
D = date(2026, 11, 13)  # Friday
NOW = datetime(2026, 11, 13, 16, 40, tzinfo=VN)
LOAI_SO = "san_xuat"

# Korean for "next year" (\u escapes; no raw Hangul in this file).
KO_NEXT_YEAR = "\ub0b4\ub144"

fails = 0
total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("OK   %s" % name)
    else:
        fails += 1
        print("SAI  %s -> %s" % (name, info))


def _frame(nguyen_van, don_vi, vi_tri):
    return {"kieu": "ky_lich", "don_vi": don_vi, "vi_tri": vi_tri,
            "nguyen_van": nguyen_van}


def main():
    future = [
        ("vi next year", "n\u0103m sau", "nam", "sau", "2027-01-01", "2027-12-31"),
        ("en next year", "next year", "nam", "sau", "2027-01-01", "2027-12-31"),
        ("ko next year", KO_NEXT_YEAR, "nam", "sau", "2027-01-01", "2027-12-31"),
        ("vi next month", "th\u00e1ng sau", "thang", "sau", "2026-12-01", "2026-12-31"),
        ("vi next quarter", "qu\u00fd sau", "quy", "sau", "2027-01-01", "2027-03-31"),
        ("vi next week", "tu\u1ea7n sau", "tuan", "sau", "2026-11-16", "2026-11-22"),
        ("vi tomorrow", "ng\u00e0y mai", "ngay", "sau", "2026-11-14", "2026-11-14"),
        ("vi year after next", "n\u0103m sau n\u1eefa", "nam", "sau_nua", "2028-01-01", "2028-12-31"),
        ("vi month after next", "th\u00e1ng sau n\u1eefa", "thang", "sau_nua", "2027-01-01", "2027-01-31"),
        ("vi quarter after next", "qu\u00fd sau n\u1eefa", "quy", "sau_nua", "2027-04-01", "2027-06-30"),
        ("vi week after next", "tu\u1ea7n sau n\u1eefa", "tuan", "sau_nua", "2026-11-23", "2026-11-29"),
    ]
    for name, text, don_vi, vi_tri, frm, to in future:
        got = KT.doi_moc(_frame(text, don_vi, vi_tri), D, NOW, LOAI_SO)
        check(name + " -> tuong_lai + span %s..%s" % (frm, to),
              isinstance(got, KT.HoiLai) and got.ly_do == "tuong_lai"
              and got.tham_so == {"from": frm, "to": to}, got)
    # Reverse: last year still resolves to its range, never HoiLai.
    got = KT.doi_moc(_frame("n\u0103m ngo\u00e1i", "nam", "truoc"), D, NOW, LOAI_SO)
    check("vi last year -> range 2025, no HoiLai",
          isinstance(got, dict) and (got.get("from"), got.get("to")) == ("2025-01-01", "2025-12-31"), got)
    got = KT.doi_moc(_frame("th\u00e1ng tr\u01b0\u1edb c", "thang", "truoc"), D, NOW, LOAI_SO)
    check("vi last month -> range 2026-10, no HoiLai",
          isinstance(got, dict) and (got.get("from"), got.get("to")) == ("2026-10-01", "2026-10-31"), got)
    # Reverse: an intraday hour still ahead today keeps empty tham_so.
    intraday = {"kieu": "trong_ngay", "nguyen_van": "7h t\u1ed1i \u0111\u1ebfn gi\u1edd",
                "ngay": {"vi_tri": "nay"}, "bat_dau": "gio",
                "gio_bat_dau_nguyen_van": "7h t\u1ed1i", "ket_thuc": "bay_gio",
                "gio_ket_thuc_nguyen_van": ""}
    got = KT.doi_moc(intraday, D, NOW, LOAI_SO)
    check("7h toi at 16:40 -> tuong_lai, tham_so still empty",
          isinstance(got, KT.HoiLai) and got.ly_do == "tuong_lai" and got.tham_so == {}, got)
    print("%s - %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
