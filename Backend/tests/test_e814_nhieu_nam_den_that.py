# -*- coding: utf-8 -*-
"""E814: several years in one time field + the cut note names the real 'to'.

(a) Consecutive years in one field ('nam 2024, 2025' / 'years 2024 and
2025' / '2024\uB144, 2025\uB144') resolve to the whole span 01/01 first
.. 31/12 last year; the existing open-period cut still applies.
(b) Years with a gap ('nam 2023, 2025') ask back (khong_ro): one span
would include a year never asked for, so nothing is guessed and no MES
call is made (doi_moc is pure by its module contract: a HoiLai return
means the turn asks back before any data call).
(c) One year ('nam 2025') and 'thang 9 nam 2026' (C1) are unchanged;
the 'tu 2024 den 2025' khoang is unchanged.
(d) A 3-month loss_time cut carries applied_to = the real 'to', and the
cat_pham_vi note in vi/en/ko names that date instead of 'until now';
when to is today the note still shows the date, never 'nay'.
Questions are written for the test (E54). 0 LLM / MES / DB / Redis.

Run: python tests/test_e814_nhieu_nam_den_that.py (from Backend).
"""
import os
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})

from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner import kieu_thoi_gian as KT  # noqa: E402
from app.planner.decision_engine import _clamp_time_range  # noqa: E402

VN = timezone(timedelta(hours=7))
DAY = date(2026, 11, 20)
NOW = datetime(2026, 11, 20, 10, 0, tzinfo=VN)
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


def frame(nv, kieu="ky_lich", don_vi="nam"):
    return {"kieu": kieu, "nguyen_van": nv, "don_vi": don_vi, "vi_tri": ""}


def span(nv, **kw):
    r = KT.doi_moc(frame(nv, **kw), DAY, NOW, "san_xuat")
    return (r.get("from"), r.get("to")) if isinstance(r, dict) else r


def askback(nv, **kw):
    r = KT.doi_moc(frame(nv, **kw), DAY, NOW, "san_xuat")
    return isinstance(r, KT.HoiLai) and r.ly_do == "khong_ro"


SPAN_2425 = ("2024-01-01", "2025-12-31")
check("vi 'nam 2024, 2025' -> 2024-01-01..2025-12-31", span("nam 2024, 2025") == SPAN_2425, span("nam 2024, 2025"))
check("en 'years 2024 and 2025' -> span", span("years 2024 and 2025") == SPAN_2425, span("years 2024 and 2025"))
check("ko '2024\uB144, 2025\uB144' -> span", span("2024\uB144, 2025\uB144") == SPAN_2425, span("2024\uB144, 2025\uB144"))
check("'nam 2023, 2024, 2025' -> 2023-01-01..2025-12-31", span("nam 2023, 2024, 2025") == ("2023-01-01", "2025-12-31"), span("nam 2023, 2024, 2025"))
check("'nam 2023, 2025' -> hoi lai khong_ro", askback("nam 2023, 2025"), span("nam 2023, 2025"))
check("'thang 9 nam 2024, 2025' -> hoi lai", askback("thang 9 nam 2024, 2025", don_vi="thang"), span("thang 9 nam 2024, 2025", don_vi="thang"))
check("'nam 2025' nhu cu", span("nam 2025") == ("2025-01-01", "2025-12-31"), span("nam 2025"))
check("'thang 9 nam 2026' nhu cu (C1)", span("thang 9 nam 2026", don_vi="thang") == ("2026-09-01", "2026-09-30"), span("thang 9 nam 2026", don_vi="thang"))
_r = KT.doi_moc({"kieu": "khoang", "tu": {"kieu": "ngay_ten", "nguyen_van": "2024", "nam_nguyen_van": "2024"}, "den": {"kieu": "ngay_ten", "nguyen_van": "2025", "nam_nguyen_van": "2025"}}, DAY, NOW, "san_xuat")
check("'tu 2024 den 2025' (khoang) nhu cu", isinstance(_r, dict) and (_r.get("from"), _r.get("to")) == SPAN_2425, _r)
_r = KT.doi_moc({"kieu": "ngay_ten", "nguyen_van": "", "nam_nguyen_van": "2024, 2025"}, DAY, NOW, "san_xuat")
check("ngay_ten nam_nguyen_van '2024, 2025' -> span", isinstance(_r, dict) and (_r.get("from"), _r.get("to")) == SPAN_2425, _r)
check("parse 'nam 2024, 2025' giu ca 2 nam", KT._parse_truong("nam 2024, 2025", None) == {"nam": 2024, "nam_cuoi": 2025}, KT._parse_truong("nam 2024, 2025", None))
try:
    KT._parse_truong("nam 2023, 2025", None)
    _raised = None
except KT.HoiLai as _e:
    _raised = _e.ly_do
check("parse 'nam 2023, 2025' hoi lai", _raised == "khong_ro", _raised)


def parse_askback(nv):
    try:
        KT._parse_truong(nv, None)
        return False
    except KT.HoiLai as _e:
        return _e.ly_do == "khong_ro"


# V3 (GS E814 round 3): month/day beside several years asks back at the
# parse level, read by the existing single-period paths per comma segment.
check("parse 'nam 2024, 2025 8/3' hoi lai", parse_askback("nam 2024, 2025 8/3"))
check("parse 'nam 2024, 2025 2024-01' hoi lai", parse_askback("nam 2024, 2025 2024-01"))
check("parse '2024/2025' hoi lai", parse_askback("2024/2025"))
check("parse 'nam 2024, 2025 9/2026' hoi lai", parse_askback("nam 2024, 2025 9/2026"))
check("parse 'nam 2024, 2025 8 / 3' hoi lai", parse_askback("nam 2024, 2025 8 / 3"))
check("parse 'nam 2024-01, 2025' hoi lai", parse_askback("nam 2024-01, 2025"))
check("parse 'nam 2024, 2025 2024-01-15' hoi lai", parse_askback("nam 2024, 2025 2024-01-15"))
_r = KT.doi_moc({"kieu": "ngay_ten", "nguyen_van": "nam 2024, 2025", "thang_nguyen_van": "9"}, DAY, NOW, "san_xuat")
check("doi_moc nv 'nam 2024, 2025' + thang field 9 hoi lai", isinstance(_r, KT.HoiLai) and _r.ly_do == "khong_ro", _r)
_r = KT.doi_moc({"kieu": "ngay_ten", "nguyen_van": "nam 2024, 2025", "ngay_nguyen_van": "8/3"}, DAY, NOW, "san_xuat")
check("doi_moc nv 'nam 2024, 2025' + ngay field '8/3' hoi lai", isinstance(_r, KT.HoiLai) and _r.ly_do == "khong_ro", _r)


def clamped(frm, to):
    plan = {"entity": "loss_time", "filters": {"from": frm, "to": to}}
    return _clamp_time_range(plan).get("range_clamped") or {}


_rc = clamped("2024-01-01", "2025-12-31")
check("cat 3 thang loss_time: applied 2025-10-01..2025-12-31", _rc.get("applied_from") == "2025-10-01" and _rc.get("applied_to") == "2025-12-31" and _rc.get("months") == 3, _rc)
for _loc in ("vi", "en", "ko"):
    _note = ktl.cau("cat_pham_vi", _loc, thang=3, tu="2025-10-01", den="2025-12-31", yeu_cau="2024-01-01")
    check("note %s co ngay to that 2025-12-31" % _loc, "2025-10-01" in _note and "2025-12-31" in _note, _note)
check("note vi khong 'den nay'", "\u0111\u1EBFn nay" not in ktl.cau("cat_pham_vi", "vi", thang=3, tu="2025-10-01", den="2025-12-31", yeu_cau="2024-01-01"))
check("note en khong 'data starts'", "data starts" not in ktl.cau("cat_pham_vi", "en", thang=3, tu="2025-10-01", den="2025-12-31", yeu_cau="2024-01-01"))
check("note ko khong ghim 'hien tai'", "\uD604\uC7AC\uAE4C\uC9C0" not in ktl.cau("cat_pham_vi", "ko", thang=3, tu="2025-10-01", den="2025-12-31", yeu_cau="2024-01-01"))
_rc2 = clamped("2026-01-01", "2026-11-20")
check("to = hom nay: applied_to van la ngay hom nay", _rc2.get("applied_to") == "2026-11-20" and _rc2.get("applied_from") == "2026-09-01", _rc2)
_note2 = ktl.cau("cat_pham_vi", "vi", thang=_rc2["months"], tu=_rc2["applied_from"], den=_rc2["applied_to"], yeu_cau="2026-01-01")
check("to = hom nay: note van dung ngay, khong 'nay'", "2026-11-20" in _note2 and "\u0111\u1EBFn nay" not in _note2, _note2)
_src = open(os.path.join(HERE, "..", "app", "app.py"), encoding="utf-8").read()
check("app.py truyen den=rc['applied_to']", 'den=rc["applied_to"]' in _src)

print("DAT - 0 loi / %d ca" % total if not fails else "HONG - %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
