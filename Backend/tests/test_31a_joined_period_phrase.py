# -*- coding: utf-8 -*-
"""3.1a (GS E195 DO): a period phrase joined across a separating word keeps the period.

DO E192 on b3bc698e, v_c_ko_ohu at 21:30: the model sent the period phrase
'오늘 오후 7시부터 지금까지' for '오늘 TMS 오후 7시부터 지금까지 생산량'. The phrase is
not one substring (TMS sits inside), so the whole frame was dropped and the turn
asked for a period the user had given (prod 6d8ea67c drops it too). Now each word
anchors on its own, in order, and the tightest real span of the question is kept.
A separating word with a digit refuses the join; hour / day spans stay one
substring. Questions and tickets are written for the test (E54).
Run: python tests/test_31a_joined_period_phrase.py (from Backend).
"""
import asyncio
import copy
import os
import sys
from datetime import datetime, timedelta, timezone

os.environ["TOOL_SCHEMA_ENABLED"] = "true"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.path.insert(0, HERE)

import _fake_selector as fs  # noqa: E402
from app.dw import gio_vn  # noqa: E402

VN = timezone(timedelta(hours=7))
CLOCK = {"now": datetime(2026, 11, 12, 21, 30, tzinfo=VN)}
gio_vn.bay_gio = lambda *a, **k: CLOCK["now"]
gio_vn.hom_nay = lambda *a, **k: CLOCK["now"].date()

from app.planner import hieu_cau as HC  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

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


def span(phrase, question):
    q = HC._chuan(question)
    return HC._joined_phrase_span(phrase, q, HC._bo_dau(q))


# Part 1: unit.
check("Korean phrase joined across 'TMS' -> real span with TMS",
      span("오늘 오후 7시부터 지금까지", "오늘 TMS 오후 7시부터 지금까지 생산량") == "오늘 tms 오후 7시부터 지금까지",
      span("오늘 오후 7시부터 지금까지", "오늘 TMS 오후 7시부터 지금까지 생산량"))
check("Vietnamese phrase joined across 'TMS'",
      span("hôm nay từ 2h chiều tới giờ", "hôm nay TMS từ 2h chiều tới giờ") == "hôm nay tms từ 2h chiều tới giờ",
      span("hôm nay từ 2h chiều tới giờ", "hôm nay TMS từ 2h chiều tới giờ"))
check("unaccented question, accented phrase",
      span("hôm nay từ 2h chiều tới giờ", "hom nay tms tu 2h chieu toi gio") == "hom nay tms tu 2h chieu toi gio",
      span("hôm nay từ 2h chiều tới giờ", "hom nay tms tu 2h chieu toi gio"))
check("separating word with a digit refuses ('2h ... 5h chieu')",
      span("từ 2h chiều", "từ 2h đến 5h chiều") is None, span("từ 2h chiều", "từ 2h đến 5h chiều"))
check("word not in the question refuses", span("hôm qua từ 7h", "hôm nay từ 7h") is None)
check("words out of order refuse", span("tới giờ từ 7h", "từ 7h tới giờ nhé") is None)
check("tightest window is chosen",
      span("hôm nay", "hôm qua với hôm nay") == "hôm nay", span("hôm nay", "hôm qua với hôm nay"))
check("single word is not joined", span("오늘", "오늘 생산량") is None)

# Part 2: end to end through the selector (fake model ticket).
EMPTY_TIME = {k: "" for k in (
    "kieu", "nguyen_van", "don_vi", "vi_tri", "so_nguyen_van", "ngay_nguyen_van",
    "thang_nguyen_van", "nam_nguyen_van", "bat_dau", "ket_thuc", "gio_bat_dau_nguyen_van",
    "gio_ket_thuc_nguyen_van", "ca_nguyen_van", "tu_nguyen_van", "den_nguyen_van")}
BASE = {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["san_luong"], "y_dinh": "",
        "nha_may": "", "nha_may_nguyen_van": "", "doi_tuong": [], "pham_vi": [], "chia_theo": [],
        "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""}, "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
        "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []}, "tham_chieu": "khong", "thieu": [],
        "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}


def run(question, lang, **time):
    tk = copy.deepcopy(BASE)
    tk["thoi_gian"] = dict(EMPTY_TIME, kieu="trong_ngay", **time)
    fs.install(lambda q: tk)
    plan = asyncio.run(ts.select(question, {"factory_code": "FAC01"}, lang))
    return (plan or {}).get("time_result")


tr = run("오늘 TMS 오후 7시부터 지금까지 생산량", "ko", nguyen_van="오늘 오후 7시부터 지금까지", vi_tri="nay",
         bat_dau="gio", ket_thuc="bay_gio", gio_bat_dau_nguyen_van="오후 7시")
check("DO frame (Korean, 21:30) -> 19:00..21:30",
      isinstance(tr, dict) and tr.get("gio_tu") == "19:00" and tr.get("gio_den") == "21:30", tr)
tr = run("hôm nay TMS từ 2h chiều tới giờ", "vi", nguyen_van="hôm nay từ 2h chiều tới giờ", vi_tri="nay",
         bat_dau="gio", ket_thuc="bay_gio", gio_bat_dau_nguyen_van="2h chiều")
check("Vietnamese joined phrase -> 14:00..21:30",
      isinstance(tr, dict) and tr.get("gio_tu") == "14:00", tr)
tr = run("từ 2h ca chiều tới giờ", "vi", nguyen_van="từ 2h ca chiều tới giờ", vi_tri="nay",
         bat_dau="gio", ket_thuc="bay_gio", gio_bat_dau_nguyen_van="2h chiều")
check("hour span is never joined ('2h chieu' across 'ca') -> frame not read as 14:00",
      not (isinstance(tr, dict) and tr.get("gio_tu") == "14:00"), tr)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
