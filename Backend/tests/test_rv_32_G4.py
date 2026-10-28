# -*- coding: utf-8 -*-
"""MUSE-R-32-G4 (M1, cross-review of MUSE-32-G4): independent checks, 0 LLM / MES / DB / Redis.
Run: python tests/test_rv_32_G4.py (from Backend) on top of the reviewed code.
Expectations come from the G4 assignment (ontology key nam_thieu: actual =
nearest not after today, plan = nearest on either side, tie -> ask again
with nam_mo_ho) and from the pre-existing inverted-range precedent
(acceptance: current month -> previous month asks again).
All identifiers and comments are in English. The Vietnamese strings below
are user input data only (the nguyen_van phrases a factory user types).
"""
import io
import os
import sys
from datetime import date, datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])


from app.planner import kieu_thoi_gian as kt  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

VN = timezone(timedelta(hours=7))


def named(nv, **k):
    return dict({"kieu": "ngay_ten", "nguyen_van": nv}, **k)


def convert(frame, today, kind):
    r = kt.doi_moc(frame, today, datetime(today.year, today.month, today.day, 10, 30, tzinfo=VN), kind)
    if isinstance(r, dict):
        return (r.get("from"), r.get("to"))
    return ("HoiLai", getattr(r, "ly_do", "?"))


def month(nv, month_text):
    return named(nv, thang_nguyen_van=month_text)


def day_month(nv, day_text, month_text):
    return named(nv, ngay_nguyen_van=day_text, thang_nguyen_van=month_text)


# Plan: month containing today is the current month, taken in full.
check("plan month containing today", convert(month("thang 10", "thang 10"), date(2026, 10, 21), "ke_hoach") == ("2026-10-01", "2026-10-31"))
# Actual: same month is clipped at today (pre-existing cut rule, unchanged).
check("actual month containing today clipped", convert(month("thang 10", "thang 10"), date(2026, 10, 21), "san_xuat") == ("2026-10-01", "2026-10-21"))
# Plan across the year boundary, both directions.
check("plan Jan 1 on Dec 31", convert(day_month("1/1", "1", "thang 1"), date(2026, 12, 31), "ke_hoach") == ("2027-01-01", "2027-01-01"))
check("plan Dec 31 on Jan 1", convert(day_month("31/12", "31", "thang 12"), date(2027, 1, 1), "ke_hoach") == ("2026-12-31", "2026-12-31"))
# Plan leap day: nearest leap year on either side wins.
check("plan Feb 29 past nearest", convert(day_month("29/2", "29", "thang 2"), date(2025, 3, 1), "ke_hoach") == ("2024-02-29", "2024-02-29"))
check("plan Feb 29 future nearest", convert(day_month("29/2", "29", "thang 2"), date(2027, 3, 1), "ke_hoach") == ("2028-02-29", "2028-02-29"))
check("plan Feb 29 one day margin", convert(day_month("29/2", "29", "thang 2"), date(2026, 2, 28), "ke_hoach") == ("2024-02-29", "2024-02-29"))
check("plan Feb 29 on the day itself", convert(day_month("29/2", "29", "thang 2"), date(2028, 2, 29), "ke_hoach") == ("2028-02-29", "2028-02-29"))
# Plan month tie: Feb 2026 ends Feb 28, Feb 2027 starts Feb 1; Aug 16 is
# exactly 169 days from both edges, so the year must be asked again.
check("plan Feb tie asks again", convert(month("thang 2", "thang 2"), date(2026, 8, 16), "ke_hoach") == ("HoiLai", "nam_mo_ho"))
check("plan Feb tie next year asks again", convert(month("thang 2", "thang 2"), date(2027, 8, 16), "ke_hoach") == ("HoiLai", "nam_mo_ho"))
# Plan range spanning the year boundary stays coherent.
check("plan range Dec to Jan", convert({"kieu": "khoang", "tu": month("thang 12", "thang 12"), "den": month("thang 1", "thang 1")}, date(2026, 10, 28), "ke_hoach") == ("2026-12-01", "2027-01-31"))
# Actual range Nov to Oct is the past cycle, clipped at today.
check("actual range Nov to Oct clipped", convert({"kieu": "khoang", "tu": month("thang 11", "thang 11"), "den": month("thang 10", "thang 10")}, date(2026, 10, 28), "san_xuat") == ("2025-11-01", "2026-10-28"))
# Plan range Nov to Oct resolves to an inverted range, so it asks again,
# matching the pre-existing inverted-range precedent.
check("plan range Nov to Oct asks again", convert({"kieu": "khoang", "tu": month("thang 11", "thang 11"), "den": month("thang 10", "thang 10")}, date(2026, 10, 28), "ke_hoach") == ("HoiLai", "khung_dao"))
# Unknown mode value falls back to the past (documented defensive default;
# the acceptance suite already rejects unknown values in the ontology).
_infer = getattr(kt, "_suy_nam_thieu", None)
check("unknown mode falls back to past", _infer is not None and _infer(lambda y: (date(y, 6, 1), date(y, 6, 1)), date(2027, 12, 1), "unknown") == (date(2027, 6, 1), date(2027, 6, 1)))
# Prompt: off means no block at all; on means exactly one block carrying
# the child-frame limit generated from the ontology.
for val, want in [("tat", 0), ("bong", 1), ("bat", 1)]:
    os.environ["HIEU_CAU_THOI_GIAN"] = val
    pr = ts._build_messages("san luong thang truoc", {}, "vi", khung=True)[0]["content"]
    check("prompt %s block count" % val, pr.count('"thoi_gian"') == want)
os.environ.pop("HIEU_CAU_THOI_GIAN", None)
os.environ["HIEU_CAU_THOI_GIAN"] = "bong"
pr_bong = ts._build_messages("san luong thang truoc", {}, "vi", khung=True)[0]["content"]
os.environ.pop("HIEU_CAU_THOI_GIAN", None)
seg = pr_bong[pr_bong.index('"thoi_gian"'):] if '"thoi_gian"' in pr_bong else ""
check("prompt on carries child limit", "ky_lich hoac ngay_ten" in seg)

print("TONG: %d kiem, %d sai" % (total, fails))
print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))  # result line for run_all (_SCORE_RES)
sys.exit(1 if fails else 0)
