# -*- coding: utf-8 -*-
"""KHOAN-P7-DATAFRESH-V2 — pin Q11 for bare "latest" clusters (GS/SP 15/11/2026).

Rule (Q11, GAN-NHAT V3): a bare "moi nhat / gan nhat / latest / most recent"
cluster is the most recent day with matching records, at most 90 days back.
The V1 ordering guard (_moi_nhat_la_thu_tu) was removed in V2: it broke real
questions whose cluster is followed by a grouping word ("theo" = group by,
not sort order), preceded by an object name that happens to contain a digit
("line 2", "EOLE 1"), or sitting near a list keyword ("order", "top").
No real user question in the bridge logs matches any of these patterns
(0 hits in ket_qua/*/luot.jsonl and in the chat-that fixture), so the whole
V1 (L) class (13 strings / 78 pairs) is reclassified as (C): Q11 period,
covered by the tester exemption (old find None, new find latest_day).

Cases: the 8 S2 probe sentences, accented and unaccented, must return
latest_day_with_data through both find() and hieu_thoi_gian(); the two
keepers ("du lieu moi nhat ngay nao", "sl moi nhat") stay latest_day.

Run:  python tests/test_latest_cluster_q11.py   (from the Backend dir).
No Groq / MES / Redis / DB is used.
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.planner import time_expressions as te  # noqa: E402

DAY = date(2026, 11, 15)  # S2 probe date
WINDOW = ("2026-08-17", "2026-11-15")  # 90-day window ending on DAY

# (accented, unaccented) pairs for the 8 probe sentences.
CASES = [
    ("sản lượng mới nhất theo máy", "san luong moi nhat theo may"),
    ("dữ liệu mới nhất theo nhà máy TMS", "du lieu moi nhat theo nha may TMS"),
    ("nhập kho gần nhất theo đối tác", "nhap kho gan nhat theo doi tac"),
    ("lỗi gần nhất theo công đoạn", "loi gan nhat theo cong doan"),
    ("sản lượng line 2 mới nhất", "san luong line 2 moi nhat"),
    ("máy EOLE 1 mới nhất chạy bao nhiêu", "may EOLE 1 moi nhat chay bao nhieu"),
    ("production order mới nhất ngày nào", "production order moi nhat ngay nao"),
    ("top lỗi mới nhất", "top loi moi nhat"),
]
KEEPERS = [
    ("dữ liệu mới nhất ngày nào", "du lieu moi nhat ngay nao"),
    ("sl mới nhất", "sl moi nhat"),
]

fails = 0
total = 0


def check(name, cond, extra=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)


def main():
    for i, (acc, plain) in enumerate(CASES, 1):
        for tag, s in (("acc", acc), ("plain", plain)):
            f = te.find(s, DAY)
            check("Q11-%d-%s find latest" % (i, tag),
                  f is not None and f.get("key") == "latest_day_with_data", str(f))
            ds = te.hieu_thoi_gian(s, DAY)
            check("Q11-%d-%s hieu_thoi_gian latest" % (i, tag),
                  any(x.get("key") == "latest_day_with_data" for x in ds), str(ds))
    f = te.find(CASES[0][0], DAY)
    check("Q11-1-acc find window 90d",
          f is not None and (f.get("from"), f.get("to")) == WINDOW, str(f))
    for i, (acc, plain) in enumerate(KEEPERS, 1):
        for tag, s in (("acc", acc), ("plain", plain)):
            f = te.find(s, DAY)
            check("KEEP-%d-%s find latest" % (i, tag),
                  f is not None and f.get("key") == "latest_day_with_data", str(f))
            ds = te.hieu_thoi_gian(s, DAY)
            check("KEEP-%d-%s hieu_thoi_gian latest" % (i, tag),
                  any(x.get("key") == "latest_day_with_data" for x in ds), str(ds))
    print("\n%d/%d ca dung" % (total - fails, total))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
