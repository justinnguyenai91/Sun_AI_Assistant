# -*- coding: utf-8 -*-
"""B78 — synthesis._open_period_note (ghi chu ky mo cho LLM): e90e86a doi "TUYET DOI khong ket luan 'dat / khong dat
KPI'" -> "khong cham…" lam mat cum cam noi RO "dat / khong dat KPI". Khoi phuc CA HAI y (vi va en): cum cam ro + khong
cham / khong goi 'kem' / khong noi OEE thap / khong du bao / noi TIEN DO. Ky dong -> khong co ghi chu.
Gio VN ghim. 0 Groq, 0 MES, 0 file. Chay: python tests/test_b78.py (tu Backend).
"""
import datetime as dt
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ.setdefault("BACKEND", "groq")
logging.disable(logging.CRITICAL)

from app.ai import synthesis as S  # noqa: E402
from app.dw import gio_vn  # noqa: E402

fails = total = 0
_GOC = gio_vn.bay_gio


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:240])


Y_VI = ("TUYET DOI khong ket luan 'dat / khong dat KPI'", "khong cham", "khong goi ty le dat thap la 'kem'",
        "khong noi OEE thap", "khong du bao", "TIEN DO")
Y_EN = ("NEVER conclude KPI 'met / not met'", "do not score", "'poor'", "do not call OEE low", "do not forecast",
        "PROGRESS")

try:
    for h, m, to, mo in ((10, 0, "2026-10-21", True), (2, 0, "2026-10-20", True), (23, 59, "2026-10-21", True),
                         (6, 0, "2026-10-20", False), (10, 0, "2026-10-19", False)):
        now = dt.datetime(2026, 10, 21, h, m, tzinfo=gio_vn.VN)
        gio_vn.bay_gio = lambda n=None, now=now: now if n is None else _GOC(n)
        for frm in (to, "2026-10-01"):
            src = {"from": frm, "to": to}
            vi, en = S._open_period_note(src, True), S._open_period_note(src, False)
            ten = "%02d:%02d %s..%s" % (h, m, frm, to)
            if not mo:
                check("%s ky dong -> khong ghi chu" % ten, vi is None and en is None, (vi, en))
                continue
            for y in Y_VI:
                check("%s vi co y %r" % (ten, y), isinstance(vi, str) and y in vi, vi)
            for y in Y_EN:
                check("%s en co y %r" % (ten, y), isinstance(en, str) and y in en, en)
finally:
    gio_vn.bay_gio = _GOC

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
