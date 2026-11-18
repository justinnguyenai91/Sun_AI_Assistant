# -*- coding: utf-8 -*-
"""KHOAN-K6-C7B (GS E552(2)(b)): the future-period span reaches time_result.

Step 1 (C7a) made doi_moc return HoiLai("tuong_lai") carrying the whole
period span in tham_so ({"from": ISO, "to": ISO}) for a whole future
calendar period. Step 2: reconcile_with_text, which turns that HoiLai
into the plan's time_result, must forward the from/to keys it carries,
so app._cau_ky_tuong_lai can name the period from time_result alone.
Before the fix time_result was {hoi_lai, nguyen_van, phrase} only.

Only reconcile_with_text is called, with hand-written frames; the clock
is pinned to Friday 2026-11-13 11:58 (VN), the same fixed day as C7a,
so the expected spans are C7a's: next year 2027-01-01..2027-12-31,
next month 2026-12-01..2026-12-31, next quarter 2027-01-01..2027-03-31,
year after next 2028-01-01..2028-12-31. No LLM / MES / DB.

Reverse pins: a HoiLai carrying no tham_so keeps the old time_result
shape exactly (no from/to keys) - an intraday hour still ahead today,
a weekday still ahead this week (both tuong_lai with empty tham_so),
and another reason altogether (ky_lich_la).

Run: cd Backend && python3 tests/test_k6_c7b_future_time_result.py
"""
import io
import os
import sys
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import gio_vn  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

VN = timezone(timedelta(hours=7))
NOW = datetime(2026, 11, 13, 11, 58, tzinfo=VN)  # Friday
_real_bay_gio = gio_vn.bay_gio
gio_vn.bay_gio = lambda now=None: NOW if now is None else _real_bay_gio(now)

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


def time_result(text, frame, tool="san_luong"):
    plan = {"kind": "data", "tool": tool, "args": {}, "khung": {"thoi_gian": frame}}
    try:
        ts._khung_luot.set({"thoi_gian": frame})
        out = ts.reconcile_with_text(plan, text, {})
        return out.get("time_result")
    finally:
        ts._khung_luot.set(None)


def ky_lich_frame(nguyen_van, don_vi, vi_tri):
    return {"kieu": "ky_lich", "don_vi": don_vi, "vi_tri": vi_tri,
            "nguyen_van": nguyen_van}


def main():
    future = [
        ("vi next year", "s\u1ea3n l\u01b0\u1ee3ng n\u0103m sau", "n\u0103m sau", "nam", "sau", "2027-01-01", "2027-12-31"),
        ("en next year", "output next year", "next year", "nam", "sau", "2027-01-01", "2027-12-31"),
        ("ko next year", "\ub0b4\ub144 \uc0dd\uc0b0\ub7c9", "\ub0b4\ub144", "nam", "sau", "2027-01-01", "2027-12-31"),
        ("vi next month", "s\u1ea3n l\u01b0\u1ee3ng th\u00e1ng sau", "th\u00e1ng sau", "thang", "sau", "2026-12-01", "2026-12-31"),
        ("en next month", "output next month", "next month", "thang", "sau", "2026-12-01", "2026-12-31"),
        ("ko next month", "\ub2e4\uc74c \ub2ec \uc0dd\uc0b0\ub7c9", "\ub2e4\uc74c \ub2ec", "thang", "sau", "2026-12-01", "2026-12-31"),
        ("vi next quarter", "s\u1ea3n l\u01b0\u1ee3ng qu\u00fd sau", "qu\u00fd sau", "quy", "sau", "2027-01-01", "2027-03-31"),
        ("en next quarter", "output next quarter", "next quarter", "quy", "sau", "2027-01-01", "2027-03-31"),
        ("ko next quarter", "\ub2e4\uc74c \ubd84\uae30 \uc0dd\uc0b0\ub7c9", "\ub2e4\uc74c \ubd84\uae30", "quy", "sau", "2027-01-01", "2027-03-31"),
        ("vi year after next", "s\u1ea3n l\u01b0\u1ee3ng n\u0103m sau n\u1eefa", "n\u0103m sau n\u1eefa", "nam", "sau_nua", "2028-01-01", "2028-12-31"),
    ]
    for name, text, phrase, don_vi, vi_tri, frm, to in future:
        tr = time_result(text, ky_lich_frame(phrase, don_vi, vi_tri)) or {}
        check(name + " -> hoi_lai tuong_lai", tr.get("hoi_lai") == "tuong_lai", tr)
        check(name + " -> from %s" % frm, tr.get("from") == frm, tr)
        check(name + " -> to %s" % to, tr.get("to") == to, tr)
        check(name + " -> phrase kept", tr.get("phrase") == phrase, tr)
    # Reverse: intraday hour still ahead today (19:00 asked at 11:58) has
    # an empty tham_so, so time_result keeps its old shape exactly.
    intraday = {"kieu": "trong_ngay", "nguyen_van": "7h t\u1ed1i \u0111\u1ebfn gi\u1edd",
                "ngay": {"vi_tri": "nay"}, "bat_dau": "gio",
                "gio_bat_dau_nguyen_van": "7h t\u1ed1i", "ket_thuc": "bay_gio",
                "gio_ket_thuc_nguyen_van": ""}
    tr = time_result("s\u1ea3n l\u01b0\u1ee3ng t\u1eeb 7h t\u1ed1i \u0111\u1ebfn gi\u1edd", intraday)
    check("intraday future hour -> old shape, no from/to",
          tr == {"hoi_lai": "tuong_lai", "nguyen_van": "7h t\u1ed1i \u0111\u1ebfn gi\u1edd",
                 "phrase": "7h t\u1ed1i \u0111\u1ebfn gi\u1edd"}, tr)
    # Reverse: Sunday of this week is still ahead on Friday; that HoiLai
    # carries no tham_so either.
    sunday = {"kieu": "ky_lich", "don_vi": "tuan", "vi_tri": "nay", "ngay_tuan": "chu_nhat",
              "nguyen_van": "ch\u1ee7 nh\u1eadt tu\u1ea7n n\u00e0y"}
    tr = time_result("s\u1ea3n l\u01b0\u1ee3ng ch\u1ee7 nh\u1eadt tu\u1ea7n n\u00e0y", sunday)
    check("weekday still ahead -> old shape, no from/to",
          tr == {"hoi_lai": "tuong_lai", "nguyen_van": "ch\u1ee7 nh\u1eadt tu\u1ea7n n\u00e0y",
                 "phrase": "ch\u1ee7 nh\u1eadt tu\u1ea7n n\u00e0y"}, tr)
    # Reverse: another reason with no tham_so (an unreadable ky_lich
    # position) also keeps the old shape.
    tr = time_result("s\u1ea3n l\u01b0\u1ee3ng th\u00e1ng l\u1ea1",
                     ky_lich_frame("th\u00e1ng l\u1ea1", "thang", "la"))
    check("other reason ky_lich_la -> old shape, no from/to",
          tr == {"hoi_lai": "ky_lich_la", "nguyen_van": "th\u00e1ng l\u1ea1",
                 "phrase": "th\u00e1ng l\u1ea1"}, tr)
    print("%s - %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
