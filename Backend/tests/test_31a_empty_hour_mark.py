# -*- coding: utf-8 -*-
"""3.1a (GS E192 DO LAP 1): a trong_ngay ticket that copied the hour but left the mark empty.

DO E192 v_b3_1640: the model sent bat_dau="" with gio_bat_dau_nguyen_van="7h toi"
and ket_thuc=bay_gio. The empty start dropped the whole period, so the turn
silently inherited the previous turn's whole day instead of asking back
(19:00 not reached at 16:40). The hour verbatim is the evidence of an hour
mark: the period is now read (16:40 -> ask back future, 21:30 -> 19:00 to now)
or asked back, never dropped. Ticket JSON is written for the test (E54).
Run: python tests/test_31a_empty_hour_mark.py (from Backend).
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
CLOCK = {"now": datetime(2026, 11, 12, 16, 40, tzinfo=VN)}
gio_vn.bay_gio = lambda *a, **k: CLOCK["now"]
gio_vn.hom_nay = lambda *a, **k: CLOCK["now"].date()

from app.planner import tool_selector as ts  # noqa: E402
from app.planner import ticket_adapter as TA  # noqa: E402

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


EMPTY_TIME = {k: "" for k in (
    "kieu", "nguyen_van", "don_vi", "vi_tri", "so_nguyen_van", "ngay_nguyen_van",
    "thang_nguyen_van", "nam_nguyen_van", "bat_dau", "ket_thuc", "gio_bat_dau_nguyen_van",
    "gio_ket_thuc_nguyen_van", "ca_nguyen_van", "tu_nguyen_van", "den_nguyen_van")}
BASE = {"loai_cau": "du_lieu", "cong_cu": "dem_serial", "chi_so": ["so_serial"], "y_dinh": "",
        "nha_may": "", "nha_may_nguyen_van": "", "doi_tuong": [], "pham_vi": [], "chia_theo": [],
        "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""}, "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
        "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []}, "tham_chieu": "", "thieu": [],
        "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}


def ticket(**time):
    t = copy.deepcopy(BASE)
    t["thoi_gian"] = dict(EMPTY_TIME, kieu="trong_ngay", **time)
    return t


def run(question, tk, hour, minute):
    CLOCK["now"] = datetime(2026, 11, 12, hour, minute, tzinfo=VN)
    fs.install(lambda q: tk)
    plan = asyncio.run(ts.select(question, {"factory_code": "FAC01"}, "vi"))
    return (plan or {}).get("time_result")


# The DO frame: empty start, hour verbatim, until now, today by position.
DO = dict(nguyen_van="7h tối đến giờ", vi_tri="nay", bat_dau="", ket_thuc="bay_gio",
          gio_bat_dau_nguyen_van="7h tối")
tr = run("7h tối đến giờ", ticket(**DO), 16, 40)
check("16:40 empty start + '7h toi' -> ask back future (not dropped)",
      isinstance(tr, dict) and tr.get("hoi_lai") == "tuong_lai", tr)
tr = run("7h tối đến giờ", ticket(**DO), 21, 30)
check("21:30 empty start + '7h toi' -> 19:00..21:30",
      isinstance(tr, dict) and tr.get("gio_tu") == "19:00" and tr.get("gio_den") == "21:30", tr)
tr = run("7h tối đến giờ", ticket(**dict(DO, vi_tri="")), 21, 30)
check("21:30 empty start and no day position -> still today 19:00..21:30",
      isinstance(tr, dict) and tr.get("gio_tu") == "19:00", tr)

# Unreadable day-part word: asks back, never dropped.
tr = run("từ 10h đêm tới giờ", ticket(nguyen_van="từ 10h đêm tới giờ", vi_tri="nay", ket_thuc="bay_gio",
                                      gio_bat_dau_nguyen_van="10h đêm"), 23, 30)
check("empty start + '10h dem' -> ask back gio_la", isinstance(tr, dict) and tr.get("hoi_lai") == "gio_la", tr)

# Morning word only: the start is the shift start (existing _morning_start rule).
tr = run("từ sáng tới giờ", ticket(nguyen_van="từ sáng tới giờ", vi_tri="nay", ket_thuc="bay_gio",
                                   gio_bat_dau_nguyen_van="sáng"), 10, 0)
check("empty start + 'sang' -> shift start, period kept",
      isinstance(tr, dict) and not tr.get("hoi_lai") and tr.get("from") == "2026-11-12", tr)

# Empty end with an end hour verbatim.
tr = run("từ 2h chiều đến 9h tối", ticket(nguyen_van="từ 2h chiều đến 9h tối", vi_tri="nay", bat_dau="gio",
                                         gio_bat_dau_nguyen_van="2h chiều", gio_ket_thuc_nguyen_van="9h tối"), 22, 0)
check("empty end + '9h toi' -> 14:00..21:00",
      isinstance(tr, dict) and tr.get("gio_tu") == "14:00" and tr.get("gio_den") == "21:00", tr)

# Unit: marks already set are never changed; no verbatim -> no mark minted.
out = {"bat_dau": "dau_ca", "gio_bat_dau_nguyen_van": "7h"}
TA._hour_marks(out)
check("set start mark kept", out["bat_dau"] == "dau_ca", out)
out = {"ket_thuc": "bay_gio"}
TA._hour_marks(out)
check("no hour verbatim -> no start mark", "bat_dau" not in out, out)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
