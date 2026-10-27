# -*- coding: utf-8 -*-
"""B65-8c tester — ca pha cua khung gio con sot (0 Groq / MES / Redis / DB).
A. duong tinh gia: cau hop le KHONG bi chan (khoang ngay, so luong, top N, thu trong tuan, ma vat tu).
B. am tinh gia: bien the cua cac cau lot (hoa/thuong, khoang trang la, am/pm, 7g-9g, 7.10-9.10 ~ ...) PHAI chan.
C. ReDoS: chuoi 50k ky tu lap < 0,5 s (co_khung_gio goi _NGAY_GIO_EN_TRUOC.search(t[:m.start()]) -> O(n^2) neu quet tien to).
Chay:  python tests/test_b65_8c_tester.py   (tu thu muc Backend)."""
import io
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner.dau_hieu_ca import co_khung_gio as kg  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


KHONG_CHAN = [
    "from 2024 to 2025", "between line A and line B", "from 7 to 9 October", "between 7 and 9 defects",
    "T7 tuần này", "T7-T8", "T2-T7 tuần trước", "từ T2 đến T7", "sản lượng tháng 7.10", "version 7.10-9.10",
    "sản lượng 7.10-9.10", "từ 7.10 đến 9.10", "top 7 to 9", "from Monday to Friday", "from 7 to 9 lines yesterday",
    "between 3 and 5 defects yesterday", "from 7 to 9 days ago", "between 5 and 8 hours of downtime yesterday",
    "T7-9 sản lượng", "T7-91 hôm qua", "from 3 to 5 pcs today", "version 1.2-3.4 hôm nay", "top 3 to 5 today lines",
    "FAC01 line 2 to 4 sản lượng hôm qua", "from 2026 to 2027 sản lượng",
]
for q in KHONG_CHAN:
    check("A khong chan nham: %r" % q, not kg(q))

CHAN = [
    "BETWEEN 7 AND 9 AM", "between 7am and 9am", "7 am-9 am", "7-9pm", "19:00 to 21:00 yesterday",
    "từ 7 giờ tới 9 giờ hôm qua", "7g-9g hôm qua", "between 7 and 9 o'clock", "between 7 and 9 am",
    "between  7  and  9 am", "between 7 and 9 a.m.", "from 7 to 9 am", "from 7 to 9 pm", "from 7 to 9 last night",
    "between 7 and 9 tonight", "T7 - 9h hôm qua", "T7–9h", "t7-9g hom qua", "7.10–9.10 hôm qua",
    "7.10 ~ 9.10 hôm qua", "７．１０-９．１０ 어제", "from 7 to 9 yesterday morning", "yesterday between 7 and 9",
    "between 7h and 9h", "from 7 until 9 yesterday", "between 7 and 9 this evening", "7시부터 9시까지 어제",
    "7-9am", "between 7:00 and 9:00",                       # B1: gio co ":" khong mo ho nhung lot (7:00 to 9:00 thi chan)
    "between 7:00 and 9:00 yesterday", "from 07:30 until 09:30",
]
for q in CHAN:
    check("B phai chan: %r" % q, kg(q))

# C. ReDoS
for ten, s in (("between 7 and 9 x50k", ("between 7 and 9 " * 3200) + "x"), ("between 7 and  x50k", "between 7 and " * 3600),
               ("from 7 to 9 x50k", ("from 7 to 9 " * 4200) + "x"), ("~ x50k", "~" * 50000), ("7.10- x50k", "7.10-" * 10000),
               ("T7- x50k", "T7-" * 17000), ("7.10 - hom qua", "7.10 - " * 7000 + "hom qua")):
    t0 = time.process_time()
    kg(s)
    dt = time.process_time() - t0
    check("C ReDoS %s %.2fs < 0.5" % (ten, dt), dt < 0.5)

print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
