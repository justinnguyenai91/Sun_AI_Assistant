# -*- coding: utf-8 -*-
"""KHOAN-KO-KHOANG-GIO-KIEM-PHIEU-SUA-V1 (M4, vong SUA 1): ticket check for
bare hour ranges below 12 whose anchored span names a non-morning day-part.

A flat ticket {kieu: trong_ngay, ...} with bare hours ('7'/'9') but a span
naming the afternoon/evening ('7-9h chieu nay', 'from 7 to 9 pm today',
Korean afternoon forms) must come back khong_ro (ask back) instead of
silently reading 07:00-09:00. Morning day-parts match hours below 12,
hours 12 or later and hours that already carry their day-part are kept,
and a span with no day-part at all is kept. Only the anchored span and
the word touching it are read, never the whole sentence (E312).

0 LLM / MES / DB. Run: PYTHONPATH=Backend python3
Backend/tests/test_ko_khoang_gio_kiem_phieu.py (repo root, .venv python).
Korean text is written with \\u escapes (BAI 59).
"""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])


def ticket(phrase, start, end):
    return {"kieu": "trong_ngay", "nguyen_van": phrase, "vi_tri": "nay",
            "bat_dau": "gio", "gio_bat_dau_nguyen_van": start,
            "ket_thuc": "gio", "gio_ket_thuc_nguyen_van": end}


def kiem_legacy(cau, phrase, start, end):
    # Flat LLM tickets are converted to the legacy shape ONCE at the caller
    # (kiem_khung docstring, SCHEMA-TONG-0611); the flat shape itself is not
    # a valid tier-1 frame (top-level vi_tri), so the check is asserted on
    # the legacy shape -- the same shape the probe's verdicts use.
    legacy = ta._legacy_thoi_gian(ticket(phrase, start, end), ta._ontology_doc())
    return hc.kiem_khung_thoi_gian({"thoi_gian": legacy}, cau)


def phai_hoi_lai(name, cau, phrase, start, end):
    got = kiem_legacy(cau, phrase, start, end)
    check(name, isinstance(got, dict) and got.get("kieu") == "khong_ro", got)


def phai_giu(name, cau, phrase, start, end):
    got = kiem_legacy(cau, phrase, start, end)
    check(name, isinstance(got, dict) and got.get("kieu") == "trong_ngay", got)


# ko3/ko4/ko8 dang (b): gio tran, span mang buoi chieu -> hoi lai.
KO3 = "\uc624\ub298 \uc624\ud6c4 7\uc2dc\ubd80\ud130 9\uc2dc\uae4c\uc9c0"
KO4 = "7\uc2dc-9\uc2dc \uc624\ud6c4"
KO8 = "\uc624\ud6c4 7\uc2dc\ubd80\ud130 9\uc2dc"
phai_hoi_lai("ko3-b tran", KO3, KO3, "7\uc2dc", "9\uc2dc")
phai_hoi_lai("ko4-b tran", KO4, KO4, "7\uc2dc", "9\uc2dc")
phai_hoi_lai("ko8-b tran", KO8, KO8, "7\uc2dc", "9\uc2dc")
# Dang (a): phieu da mang buoi dung -> giu ket qua cu.
phai_giu("ko3-a mang buoi", KO3, KO3, "\uc624\ud6c4 7\uc2dc", "9\uc2dc")
phai_giu("ko4-a mang buoi", KO4, KO4, "7\uc2dc", "9\uc2dc \uc624\ud6c4")
phai_giu("ko8-a mang buoi", KO8, KO8, "\uc624\ud6c4 7\uc2dc", "9\uc2dc")
# Doi chung giu: buoi sang khop gio < 12; gio >= 12; cau khong buoi.
# So 1 chu so tran khong neo duoc (E312, _CUM_TOI_THIEU=2; vong sau), nen ca
# doi chung sang dung gio co don vi -- cung ngu nghia: sang + gio < 12 -> giu.
KO5 = "\uc624\ub298 \uc624\uc804 7\uc2dc\ubd80\ud130 9\uc2dc\uae4c\uc9c0"
phai_giu("ko5 sang giu", KO5, KO5, "7\uc2dc", "9\uc2dc")
KO6 = "13-15 \uc624\ub298 \uc624\ud6c4"
phai_giu("ko6 13-15 giu", KO6, KO6, "13", "15")
NOBUOI = "7\uc2dc\ubd80\ud130 9\uc2dc\uae4c\uc9c0"
phai_giu("khong buoi giu", NOBUOI, NOBUOI, "7\uc2dc", "9\uc2dc")
phai_giu("vi sang giu", "t\u1eeb 7h \u0111\u1ebfn 9h s\u00e1ng nay", "t\u1eeb 7h \u0111\u1ebfn 9h s\u00e1ng nay", "7h", "9h")
# vi/en tran mang buoi chieu/toi -> hoi lai.
phai_hoi_lai("vi chieu tran", "t\u1eeb 7h \u0111\u1ebfn 9h chi\u1ec1u nay", "t\u1eeb 7h \u0111\u1ebfn 9h chi\u1ec1u nay", "7h", "9h")
phai_hoi_lai("en pm tran", "from 7:00 to 9:00 pm today", "from 7:00 to 9:00 pm today", "7:00", "9:00")
# Cum lien ke span: buoi nam ngay truoc span hep, khong trong span -> hoi lai.
phai_hoi_lai("ke span chieu", KO3, "7\uc2dc\ubd80\ud130 9\uc2dc\uae4c\uc9c0", "7\uc2dc", "9\uc2dc")
# Dot bien (d): buoi o cho khac trong cau (ten line), cach span mot tu -> giu.
LINE = "\uc624\ud6c4 \ub77c\uc778 7\uc2dc\ubd80\ud130 9\uc2dc\uae4c\uc9c0 \uc0dd\uc0b0\ub7c9"
phai_giu("buoi ten line giu", LINE, "7\uc2dc\ubd80\ud130 9\uc2dc\uae4c\uc9c0", "7\uc2dc", "9\uc2dc")

print("DAT \u2014 0 loi / %d ca" % total if fails == 0 else "HONG \u2014 %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
