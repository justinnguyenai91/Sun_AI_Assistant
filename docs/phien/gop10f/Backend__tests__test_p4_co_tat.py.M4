# -*- coding: utf-8 -*-
"""3.1a — co bo_nhan_cau_yaml TAT = hanh vi y het sun/job (ca92b788) cua time_expressions.find / hieu_thoi_gian.

Ky vong ghi bang cach CHAY tren sun/job truoc khi gop (today = 2026-10-21), khong chep regex.
Chay: cd Backend && ../.venv/bin/python tests/test_p4_co_tat.py
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app.planner import thoi_gian_ghep as TG  # noqa: E402
from app.planner import time_expressions as T  # noqa: E402

TODAY = date(2026, 10, 21)
LOI = []


def check(ten, ok, got=None):
    print(("OK   " if ok else "SAI  ") + ten + ("" if ok else " -> %r" % (got,)))
    if not ok:
        LOI.append(ten)


def f(d):
    return None if d is None else (d["from"], d["to"], d["key"])


def h(cau):
    return [(x["loai"], x["key"], x.get("from"), x.get("to")) for x in T.hieu_thoi_gian(cau, TODAY)]


# (cau, find(), hieu_thoi_gian()) tren sun/job
CA = [
    ("từ sáng tới giờ", None, []),
    ("since this morning", None, [("hoi_lai", "ky_mo_ho", None, None)]),
    ("오늘 아침부터 지금까지", ("2026-10-21", "2026-10-21", "today"),
     [("moc", "today", "2026-10-21", "2026-10-21"), ("moc", "now", "2026-10-21", "2026-10-21")]),
    ("từ 8h tới giờ", None, []),
    ("hôm qua", ("2026-10-20", "2026-10-20", "yesterday"), [("moc", "yesterday", "2026-10-20", "2026-10-20")]),
    ("tuần này", ("2026-10-19", "2026-10-25", "this_week"), [("moc", "this_week", "2026-10-19", "2026-10-25")]),
    ("sáng giờ sản lượng TMS", None, []),
    ("từ đầu ca tới giờ", None, []),
    ("hôm qua từ sáng tới giờ", None,
     [("moc", "yesterday", "2026-10-20", "2026-10-20"), ("hoi_lai", "time_window", None, None)]),
    ("from 8am until now", ("2026-10-21", "2026-10-21", "now"), [("moc", "now", "2026-10-21", "2026-10-21")]),
]

check("co mac dinh TAT (yaml)", TG.bat() is False, TG.bat())
# GS E326: intended KOEN change, exact strings only (any other diff stays red).
# "오늘 아침부터 지금까지" binds a day-part ("오늘 아침") with anchor words
# ("부터 ... 까지"), so V5 item 1 applies: the day-part yields no today
# marker. find() was already None; hieu_thoi_gian() now emits only the
# "now" moc instead of the old "today" + "now" pair. The CA row above keeps
# the old sun/job expectation; the exemption below states the new one.
_KOEN_E326 = {
    "오늘 아침부터 지금까지": (None, [("moc", "now", "2026-10-21", "2026-10-21")]),
}

for cau, kv_find, kv_hieu in CA:
    if cau in _KOEN_E326:
        kv_find, kv_hieu = _KOEN_E326[cau]
    check("find %r y het sun/job" % cau, f(T.find(cau, TODAY)) == kv_find, f(T.find(cau, TODAY)))
    check("hieu_thoi_gian %r y het sun/job" % cau, h(cau) == kv_hieu, h(cau))
    check("find %r khong dinh khoa ghep" % cau, "ghep" not in (T.find(cau, TODAY) or {}), T.find(cau, TODAY))

# co BAT (monkeypatch, khong sua yaml) thi bo nhan cau chay: it nhat 'từ sáng tới giờ' ra moc ghep
_g = TG.bat
TG.bat = lambda: True
try:
    r = T.find("từ sáng tới giờ", TODAY)
    check("co BAT: 'từ sáng tới giờ' ra moc ghep (doi chieu: co tat la None)", r is not None and r.get("ghep") is True, r)
finally:
    TG.bat = _g

print("HONG %d loi" % len(LOI) if LOI else "OK — p4_co_tat")
print("%s — %d loi" % ("CO LOI" if LOI else "DAT", len(LOI)))
sys.exit(1 if LOI else 0)
