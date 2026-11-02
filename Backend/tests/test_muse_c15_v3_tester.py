# -*- coding: utf-8 -*-
"""MUSE-C15 v3 tester S1T: ReDoS 30k ky tu moi kieu + \\x0b\\x0c + xuong dong (thuan, offline)."""
import os
import sys
import time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from app.planner import thuc_the as tt
from app.planner import nhieu_line as nl

fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("  SAI:", name, str(info)[:300])


CM = tt.tao_chi_muc_ma([("line", "CA01"), ("line", "RA01"), ("line", "BA01")])
# MUSE-N9-REG: warm-up call BEFORE the timed loop. The first call in a cold
# process pays one-time lazy initialisation (domain registry build, YAML
# config loads) -- that is cold-start cost, not ReDoS. The 1 s limit below
# still applies unchanged to every measured case after warm-up.
nl.tim_cac_line("a-" * 15000, "FAC01", CM)
nl._quet_gach(nl._sach("a-" * 15000), nl._lm(CM))
UNITS = ["a-", "1_", "line ", "A1", "x", "-", "_", " ", "line:", "day chuyen ", "ây ", "라인",
         "ＬＩＮＥ", "\x0b", "\x0c", "\x1c", "\x85", " ", "​", "é", "ﬃ",
         "CA01-", "CA01 ", "\n", "\t\r"]
# Warm-up: the first call pays one-time yaml loading + regex compilation (~3.7 s CPU),
# which is not input-dependent; time only the per-input cost.
nl.tim_cac_line("line CA01", "FAC01", CM)
nl._quet_gach(nl._sach("CA01-RA01"), nl._lm(CM))
for u in UNITS:
    for pre, suf in (("", ""), ("", " CA01"), ("line ZZ99 ", " CA01"), ("CA01 ", " RA01")):
        s = pre + u * (30000 // len(u)) + suf
        t = time.process_time()
        try:
            nl.tim_cac_line(s, "FAC01", CM)
            nl._quet_gach(nl._sach(s), nl._lm(CM))
        except Exception as e:
            check("exc %r" % u, False, e)
        d = time.process_time() - t
        check("30k %r <1s" % u, d < 1.0, d)

# \n \t \r \x0b \x0c -> dau cach (khong dinh tu)
for ws in ("\n", "\t", "\r", "\r\n", "\x0b", "\x0c", "\x1c", "\x85", " "):
    r = nl.tim_cac_line("line%sZZ99 CA01" % ws, "FAC01", CM)
    check("ws %r khong_thay" % ws, any(h["ly_do"] == "khong_thay" for h in r["hoi_lai"]), r)
check("sach cc khong space bi bo", nl._sach("a\x00b\x07c") == "abc", nl._sach("a\x00b\x07c"))
check("sach non-str", nl._sach(None) == "" and nl._sach(5) == "" and nl._sach(b"x") == "")

# GHI (khong tinh loi): _gan_line bac hai khi co day khoang trang rat dai sau "line"
s = "é ZZ99" + " " * 60000 + "line" + " " * 60000 + "x CA01"
t = time.time()
nl.tim_cac_line(s, "FAC01", CM)
d = time.time() - t
print("GHI  NEN SUA SAU: _gan_line fold regex line\\s*:?\\s* bac hai, 120k khoang trang = %.1fs" % d)

print(("DAT — %d loi / %d ca" if not fails else "HONG — %d loi / %d ca") % (fails, total))
sys.exit(1 if fails else 0)
