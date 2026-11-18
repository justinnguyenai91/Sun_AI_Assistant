# -*- coding: utf-8 -*-
"""KHOAN-K6-C3-HOM-NAY-NGAY-TEN-SUA-V1 (M4, GS E551(1)): an empty named-day
frame pointing at today normalizes to the calendar-day frame before the
check rejects it.

A named-day frame (kieu ngay_ten) with no day/month/year part and vi_tri
nay carries no date the ontology can read: vi_tri is not a ngay_ten field
(foreign_time_value) and the empty named-day rule rejects it again, so
the period asked back before doi_moc ever saw it. _kiem_khung rewrites
such a bare frame to ky_lich don_vi ngay vi_tri nay (the 'hom nay'
registration the check already accepts), keeping nguyen_van; doi_moc then
returns today. A dated frame stays ngay_ten, and any other position keeps
the old flow.

Only kiem_khung + doi_moc are called, with hand-written frames and a fixed
reference day. No LLM / MES / DB / network. Korean is written with unicode
escapes. Run: cd Backend && python3 tests/test_k6_c3_today_named_day.py.
"""
import copy
import io
import logging
import os
import sys
from datetime import date, datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})

logging.disable(logging.CRITICAL)

from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import kieu_thoi_gian as kt  # noqa: E402

VN = timezone(timedelta(hours=7))
D = date(2026, 11, 18)
NOW = datetime(2026, 11, 18, 10, 30, tzinfo=VN)
LOAI_SO = "san_xuat"
TODAY = ("2026-11-18", "2026-11-18")
DATED = ("2026-11-15", "2026-11-15")
KO_TODAY = "\uc624\ub298"

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("FAIL ", name, "->", repr(got)[:400])


def frame(sentence, time_frame):
    obj = {"kind": "data", "khung": {"loai_cau": "data", "chi_so": ["oee"], "thoi_gian": time_frame}}
    return hc.kiem_khung(copy.deepcopy(obj), sentence)


def _range_of(time_frame):
    res = kt.doi_moc(copy.deepcopy(time_frame), D, NOW, LOAI_SO)
    if isinstance(res, dict):
        return (res.get("from"), res.get("to"))
    return getattr(res, "ly_do", res)


# The empty-slot shape the model returns (test_khoan_nhom2 _TG): every
# unused field is an empty string. Normalization drops those slots with
# the frame it builds, so the check sees a bare calendar-day frame.
def _empty_named_day(phrase, position="nay"):
    return {"kieu": "ngay_ten", "nguyen_van": phrase, "don_vi": "", "vi_tri": position,
            "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "",
            "nam_nguyen_van": "", "bat_dau": "", "ket_thuc": "",
            "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
            "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""}


def expect_today(name, sentence, phrase):
    tg = _empty_named_day(phrase)
    before = copy.deepcopy(tg)
    r = frame(sentence, tg)
    check(name + ": frame kept", r is not None, r)
    check(name + ": input frame not mutated", tg == before, tg)
    got = (r or {}).get("thoi_gian")
    check(name + ": normalized to ky_lich today",
          got == {"kieu": "ky_lich", "nguyen_van": phrase, "don_vi": "ngay", "vi_tri": "nay"}, got)
    if isinstance(got, dict):
        check(name + ": doi_moc is today", _range_of(got) == TODAY, _range_of(got))


def expect_not_normalized(name, sentence, time_frame):
    r = frame(sentence, time_frame)
    got = (r or {}).get("thoi_gian")
    check(name + ": not a calendar-day frame",
          got is None or got.get("kieu") != "ky_lich", got)


# Empty named-day frame + vi_tri nay -> calendar day today (vi/en/ko).
expect_today("today vi", "s\u1ea3n l\u01b0\u1ee3ng h\u00f4m nay", "h\u00f4m nay")
expect_today("today en", "output today", "today")
expect_today("today ko", KO_TODAY + " \uc0dd\uc0b0 \uc2e4\uc801", KO_TODAY)

# Reverse: a dated named-day frame keeps its kind and its date. The bare
# frame is the shape the ontology examples use; the full empty-slot shape
# carries foreign empty fields and drops for that reason alone.
dated = {"kieu": "ngay_ten", "nguyen_van": "ng\u00e0y 15/11", "ngay_nguyen_van": "15/11"}
r = frame("s\u1ea3n l\u01b0\u1ee3ng ng\u00e0y 15/11", dated)
got = (r or {}).get("thoi_gian")
check("dated: frame kept", r is not None, r)
check("dated: kind stays ngay_ten", got is not None and got.get("kieu") == "ngay_ten", got)
if isinstance(got, dict):
    check("dated: doi_moc is 15/11", _range_of(got) == DATED, _range_of(got))

# Reverse: a date part blocks normalization even with vi_tri nay: the
# frame must not become today.
expect_not_normalized("dated with nay not normalized", "s\u1ea3n l\u01b0\u1ee3ng ng\u00e0y 15/11",
                      {"kieu": "ngay_ten", "nguyen_van": "ng\u00e0y 15/11",
                       "ngay_nguyen_van": "15/11", "vi_tri": "nay"})

# Reverse: an empty named-day frame with another position keeps the old
# flow (dropped, never a calendar-day frame).
expect_not_normalized("empty with truoc not normalized", "s\u1ea3n l\u01b0\u1ee3ng h\u00f4m qua",
                      {"kieu": "ngay_ten", "nguyen_van": "h\u00f4m qua", "vi_tri": "truoc"})

print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
