# -*- coding: utf-8 -*-
"""E872: a Korean year+month phrase resolves to that month, not the whole year.

Root cause (BAO-KHOANH-E870 S1): _khung_ngay_ten cut the year digits out
of '2025\uB144 9\uC6D4' but left the bare year unit behind, and
_parse_truong then read that unit before the month digit as year 9,
blocking the month, so only the year survived (2025-01-01..2025-12-31).
The fix cuts the year number together with its adjacent unit.

Every case runs the real path: ticket -> to_legacy_obj -> kiem_khung ->
doi_moc. Korean phrases are written as \\u escapes (E869: no Hangul
literal outside the shared sources). Both year/month orders are covered
where the parser reads them (GS E873); the English day form is left out
because the parser reads it as the month only, a separate pre-existing
gap, not this fix. 0 LLM / MES / DB.

Run: python tests/test_e872_ko_year_month.py (from Backend).
"""
import io
import os
import sys
from datetime import date, datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import kieu_thoi_gian as KT  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402

VN = timezone(timedelta(hours=7))
DAY = date(2026, 10, 21)
NOW = datetime(2026, 10, 21, 10, 30, tzinfo=VN)
fails = 0
total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("OK  ", name)
    else:
        fails += 1
        print("SAI ", name, "" if info is None else "-> %s" % (info,))


def _run(phrase, sentence=None, kieu="ky_lich", don_vi="thang"):
    cau = sentence or phrase
    ticket = {"loai_cau": "du_lieu", "cong_cu": "defect",
              "thoi_gian": {"kieu": kieu, "nguyen_van": phrase,
                            "don_vi": don_vi, "vi_tri": "nay"}}
    obj = ta.to_legacy_obj(ticket, question=cau)
    cleaned = hc.kiem_khung(obj, cau)
    r = KT.doi_moc(cleaned.get("thoi_gian"), DAY, NOW, "san_xuat")
    return (r.get("from"), r.get("to")) if isinstance(r, dict) else r


def _month(phrase, year, month, sentence=None, kieu="ky_lich"):
    want = ("%d-%02d-01" % (year, month),
            "%d-%02d-%s" % (year, month, {1: "31", 9: "30", 10: "31", 12: "31"}[month]))
    check("%r -> %s..%s" % (phrase, want[0], want[1]),
          _run(phrase, sentence, kieu) == want, _run(phrase, sentence, kieu))


# KO, year before month: the broken order (whole year on the base).
_month("2025\uB144 1\uC6D4", 2025, 1)
_month("2025\uB144 9\uC6D4", 2025, 9)
_month("2025\uB144 10\uC6D4", 2025, 10)
_month("2025\uB144 12\uC6D4", 2025, 12)
# KO, the reported sentence: '2025\uB144 9\uC6D4 \uBD88\uB7C9'.
_month("2025\uB144 9\uC6D4", 2025, 9, sentence="2025\uB144 9\uC6D4 \uBD88\uB7C9")

# KO, month before year: already right on the base, must stay right.
_month("1\uC6D4 2025\uB144", 2025, 1)
_month("9\uC6D4 2025\uB144", 2025, 9)
_month("10\uC6D4 2025\uB144", 2025, 10)
_month("12\uC6D4 2025\uB144", 2025, 12)

# KO, year+month+day: year-first asked back on the base, month-first was fine.
check("'2025\uB144 9\uC6D4 15\uC77C' -> 2025-09-15",
      _run("2025\uB144 9\uC6D4 15\uC77C") == ("2025-09-15", "2025-09-15"),
      _run("2025\uB144 9\uC6D4 15\uC77C"))
check("'15\uC77C 9\uC6D4 2025\uB144' -> 2025-09-15",
      _run("15\uC77C 9\uC6D4 2025\uB144") == ("2025-09-15", "2025-09-15"),
      _run("15\uC77C 9\uC6D4 2025\uB144"))
# Note: a top-level ngay_ten ticket is not a real shape - kiem_khung
# already rejects it as khong_ro (ngay_ten only rides as a khoang
# sub-frame), so no ngay_ten case is asserted here.

# KO, month without a year: keep the current behaviour (nearest past year).
_month("9\uC6D4", 2026, 9)
_month("1\uC6D4", 2026, 1)

# VI control, both orders, unchanged.
_month("th\u00e1ng 9 n\u0103m 2025", 2025, 9)
_month("n\u0103m 2025 th\u00e1ng 9", 2025, 9)
_month("th\u00e1ng 1 n\u0103m 2025", 2025, 1)
_month("n\u0103m 2025 th\u00e1ng 1", 2025, 1)
_month("th\u00e1ng 10 n\u0103m 2025", 2025, 10)
_month("n\u0103m 2025 th\u00e1ng 10", 2025, 10)
_month("th\u00e1ng 12 n\u0103m 2025", 2025, 12)
_month("n\u0103m 2025 th\u00e1ng 12", 2025, 12)
check("'ng\u00e0y 15 th\u00e1ng 9 n\u0103m 2025' -> 2025-09-15",
      _run("ng\u00e0y 15 th\u00e1ng 9 n\u0103m 2025") == ("2025-09-15", "2025-09-15"),
      _run("ng\u00e0y 15 th\u00e1ng 9 n\u0103m 2025"))

# EN control, both orders, unchanged.
_month("September 2025", 2025, 9)
_month("2025 September", 2025, 9)
_month("January 2025", 2025, 1)
_month("2025 January", 2025, 1)
_month("October 2025", 2025, 10)
_month("2025 October", 2025, 10)
_month("December 2025", 2025, 12)
_month("2025 December", 2025, 12)

print("%s - %d loi / %d ca" % ("CO LOI" if fails else "DAT", fails, total))
print("Passed: %d/%d" % (total - fails, total))
