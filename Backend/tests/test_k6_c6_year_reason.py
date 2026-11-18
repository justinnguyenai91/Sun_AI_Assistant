# -*- coding: utf-8 -*-
"""KHOAN-K6-C6-HOILAI-NAM-SUA-V3-L2: the tier-2 HoiLai reason
'nam_tuong_doi_la' is mapped in the ontology table
(khung.thoi_gian_hoi_lai) to 'hoi_ky_khong_ro'.

The mapping is checked through the ontology table itself, not through
the _hoi_ky fallback: on the base the table has no such row, so the
table check fails even though _hoi_ky would still render the generic
question via its fallback. A year phrase naming 300 years ago
(vi/en/ko) raises HoiLai 'nam_tuong_doi_la' from doi_moc, and the
question asked for it is exactly the generic hoi_ky_khong_ro template
with the phrase -- behaviour unchanged by the mapping, because the
fallback rendered the same template before. No Groq / MES / DB.
Hangul is written as unicode escapes.

Run: cd Backend && python3 tests/test_k6_c6_year_reason.py
"""
import io
import os
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu-32r-v2", "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
    "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false", "DATABASE_ENABLED": "false",
})
for _k in ("HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN"):
    os.environ.pop(_k, None)

from app import app as appmod  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner.kieu_thoi_gian import HoiLai, doi_moc  # noqa: E402
from app.yaml_chat import nap_chat  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:300],))


def table_from_ontology():
    with open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8") as f:
        doc = nap_chat(f) or {}
    return (doc.get("khung") or {}).get("thoi_gian_hoi_lai") or {}


GENERIC = "hoi_ky_khong_ro"
table = table_from_ontology()
check("table maps nam_tuong_doi_la through ontology (not fallback)",
      table.get("nam_tuong_doi_la") == GENERIC, table.get("nam_tuong_doi_la"))
check("table does not map nam_tuong_doi_la to hoi_ky_nam_mo_ho",
      table.get("nam_tuong_doi_la") != "hoi_ky_nam_mo_ho", table.get("nam_tuong_doi_la"))

HN = date(2026, 11, 17)
BG = datetime(2026, 11, 17, 10, 0, tzinfo=timezone(timedelta(hours=7)))
CASES = [
    ("vi", "s\u1ed1 li\u1ec7u 300 n\u0103m tr\u01b0\u1edbc", "300 n\u0103m tr\u01b0\u1edbc"),
    ("en", "300 years ago", "300 years ago"),
    ("ko", "300\ub144 \uc804", "300\ub144 \uc804"),
]
for lc, phrase, nam in CASES:
    frame = {"kieu": "ngay_ten", "nguyen_van": phrase,
             "thang_nguyen_van": "", "nam_nguyen_van": nam}
    r = doi_moc(frame, HN, BG, "san_xuat")
    check("%s: 300-year phrase raises HoiLai nam_tuong_doi_la" % lc,
          isinstance(r, HoiLai) and r.ly_do == "nam_tuong_doi_la", r)
    q = appmod._hoi_ky(lc, time_result={"hoi_lai": "nam_tuong_doi_la", "phrase": phrase})
    gen = ktl.cau(GENERIC, lc, phrase=phrase)
    check("%s: question is the generic hoi_ky_khong_ro template with the phrase" % lc,
          isinstance(q, str) and q.strip() and q == gen, q)

print("DAT %d / %d, SAI %d" % (total - fails, total, fails))
print("%d/%d ca dung" % (total - fails, total))
raise SystemExit(1 if fails else 0)
