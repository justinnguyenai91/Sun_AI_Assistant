# -*- coding: utf-8 -*-
"""MUSE-C12 vong 2 — tester S3: offset gio/phut bien, gio_vn.VN, bo va "abc" ma duoi rac van None.
0 Groq, 0 MES, 0 file."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app.ai import moc_noi_tai as M  # noqa: E402
from app.dw import gio_vn  # noqa: E402

fails = total = 0


def chk(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:160])


D = dt.date
BASE = "2026-09-15T23:00:00"

# 1. offset hop le: moi gio 00..23 x phut {00,15,30,45,59} x dau +/- -> ngay VN tinh tay
for sign in "+-":
    for hh in range(24):
        for mm in (0, 15, 30, 45, 59):
            off = dt.timedelta(hours=hh, minutes=mm) * (1 if sign == "+" else -1)
            s = "%s%s%02d:%02d" % (BASE, sign, hh, mm)
            ex = (dt.datetime(2026, 9, 15, 23, 0) - off + dt.timedelta(hours=7)).date()
            chk("offset hop le %s" % s, M._ngay(s) == ex, M._ngay(s))

# 2. offset rac: gio >= 24, phut >= 60, chu, thieu chu so -> None (khong doan)
RAC = []
for sign in "+-":
    RAC += ["%s%s%02d:00" % (BASE, sign, h) for h in (24, 25, 30, 99)]
    RAC += ["%s%s00:%02d" % (BASE, sign, m) for m in (60, 61, 75, 99)]
    RAC += ["%s%s%s" % (BASE, sign, x) for x in ("ab:cd", "0a:00", "00:0b", "7:00", "07:0", "07-00", "0700", "07", "")]
RAC += [BASE + "+23:60", BASE + "-24:00", BASE + "+٠٧:٠٠", BASE + "+０７:００"]
for s in RAC:
    chk("offset rac %s" % s, M._ngay(s) is None, M._ngay(s))

# 3. duoi rac sau T (bo va "abc" phai van chan theo lop)
for t in ("abc", "ABC", "abc2", "Abc12:00", "xyz", "08:00xyz", "08:00:00abc", "zz", "08:00 abc"):
    s = "2026-09-15T" + t
    chk("duoi rac %s" % s, M._ngay(s) is None, M._ngay(s))

# 4. mui gio VN dung chung gio_vn.VN; datetime aware doi sang ngay VN
chk("VN la gio_vn.VN", M._ngay(dt.datetime(2026, 10, 18, 17, 30, tzinfo=dt.timezone.utc)) == D(2026, 10, 19))
chk("VN +7 giu ngay", M._ngay(dt.datetime(2026, 10, 18, 23, 59, tzinfo=gio_vn.VN)) == D(2026, 10, 18))
chk("cuoi nam", M._ngay("2026-12-31T17:00:00Z") == D(2027, 1, 1))
chk("bien 16:59:59Z", M._ngay("2026-12-31T16:59:59Z") == D(2026, 12, 31))
src = open(M.__file__, encoding="utf-8").read()
import re  # noqa: E402
chk("khong tu tao +7", not re.search(r"hours\s*=\s*7|(?<![\w.])timezone\(|_TZ\(", src),
    re.findall(r".*(?:hours\s*=\s*7|(?<![\w.])timezone\(|_TZ\().*", src))

print(("DAT — 0 loi / %d ca" % total) if not fails else ("CO LOI — %d loi / %d ca" % (fails, total)))
sys.exit(1 if fails else 0)
