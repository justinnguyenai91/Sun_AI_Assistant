# -*- coding: utf-8 -*-
"""Kiem thu doc lap B07a vong 6 (sun-tester) — mat_so_0 khong che ma sai that, node_id chu so la, trung khac hoa.

KHONG DB / docker / LLM: doc_danh_muc va kiem_db bi thay bang ham gia; file trong mkdtemp, xoa qua dung bien do.
Chay:  python tests/test_ten_goi_tester_v3.py      (tu thu muc Backend)
"""
import csv
import io
import logging
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import ten_goi as tg  # noqa: E402

logging.disable(logging.CRITICAL)
fails = 0
CSV_THAT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "docs", "ten-goi", "ung-vien-B07.csv"))


def check(name, cond):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name)


# ------------------------------------------------------------ 1. mat_so_0: chi la dau vet Excel (ma TOAN SO)
check("208 vs 0208 la dau vet Excel", tg.mat_so_0("208", "0208"))
check("8 vs 0008 la dau vet Excel", tg.mat_so_0("8", "0008"))
check("209 vs 0208 la ma sai", not tg.mat_so_0("209", "0208"))
# Excel chi bo so 0 dau o o TOAN SO; "06S1" Excel giu nguyen -> "6S1" la go sai, khong duoc chi canh bao
check("6S1 vs 06S1 (ma co chu) phai la ma sai", not tg.mat_so_0("6S1", "06S1"))
check("A vs 0A (ma co chu) phai la ma sai", not tg.mat_so_0("A", "0A"))
check("1E5 vs 01E5 (ma co chu) phai la ma sai", not tg.mat_so_0("1E5", "01E5"))
# o ma bi xoa trang khong phai dau vet Excel
check("ma rong vs 0 phai la ma sai", not tg.mat_so_0("", "0"))
check("ma rong vs 00 phai la ma sai", not tg.mat_so_0("", "00"))


# ------------------------------------------------------------ 2. --kiem tren file sua tay: khong traceback
def run_kiem(path):
    tg.doc_danh_muc = lambda: []
    tg.kiem_db = lambda rows: []
    try:
        return tg.main(["--kiem", path])
    except SystemExit as e:
        return "EXIT %s" % e.code
    except Exception as e:  # noqa: BLE001
        return "EXC %s" % type(e).__name__


base_rows = tg.doc_csv(CSV_THAT)


def ghi(path, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(tg.COLUMNS)
        for r in rows:
            w.writerow([tg.boc_o(r.get(c, "")) for c in tg.COLUMNS])


t = tempfile.mkdtemp(prefix="sun_test_ten_goi_v3_")
try:
    for v in ("²", "¹²", "①"):
        r2 = [dict(r) for r in base_rows]
        r2[0]["node_id"] = v
        p = os.path.join(t, "node.csv")
        ghi(p, r2)
        check("kiem node_id %r (str.isdigit dung, int() nem) -> rc 1, khong nem" % v, run_kiem(p) == 1)
    r2 = [dict(r) for r in base_rows] + [dict(base_rows[0], ten_goi=base_rows[0]["ten_goi"].lower() + " ")]
    p = os.path.join(t, "trung.csv")
    ghi(p, r2)
    check("kiem dong trung chi khac hoa/khoang trang ten_goi -> co loi trung",
          any("trung" in e for e in tg.kiem_dong(tg.doc_csv(p))))
finally:
    shutil.rmtree(t)

print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
