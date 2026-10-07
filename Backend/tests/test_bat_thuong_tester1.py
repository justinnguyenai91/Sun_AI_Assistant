# -*- coding: utf-8 -*-
"""B12a — tester doc lap vong 1 (app/dw/bat_thuong.py). Du lieu gia, khong Groq / MES / sun_dw.

Phan lon ca bien da nam trong tests/test_bat_thuong.py (151 ca, 22 dot bien) cua coder; bo nay chi khoa lai
vai ca bien gioi han da kiem tay nhung chua co trong repo, de khong lap lai khi sua code sau nay:
  * ranh gioi nam 31/12 -> 01/01 (nen 28 ngay vat qua nam, khong OverflowError / lech ngay).
  * tieu de CSV co COT TRUNG TEN (hong tay ngoai Excel) -> kiem_file bao SAI, khong lang le mat cot.
  * bang SQL rong (sql_ngay tra []) -> xuat() khong vang, tra 0 dong, tk dung dang.
  * dong co nha_may la chu La tinh/Han Quoc la (khong thuoc FACTORIES, khong the xay ra tu SQL thuc vi sql_ngay
    da loc IN ('FAC01','DJVN1'), nhung ham cham() thuan khong duoc vang khi gap gia tri la — phong thu hai phia).
"""
import datetime as dt
import io
import os
import sys
import tempfile
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import bat_thuong as bt  # noqa: E402

D = dt.date
ca = 0
loi = []


def kiem(ten, dung):
    global ca
    ca += 1
    if not dung:
        loi.append(ten)


# 1) ranh gioi nam: ky 2027-01-01..2027-01-03, nen keo lui vat qua 2026-12-31 -> 2027-01-01
d0, d1 = bt.kiem_ky(D(2027, 1, 1), D(2027, 1, 3), hom_nay=D(2027, 2, 1))
sql = bt.sql_ngay(d0, d1)
import re
m = re.search(r"DATE '(\S+)' AND DATE '(\S+)'", sql)
kiem("ranh gioi nam: kiem_ky khong nem loi", (d0, d1) == (D(2027, 1, 1), D(2027, 1, 3)))
kiem("ranh gioi nam: moc nen vat qua 31/12 dung (2026-12-04)", m is not None and m.group(1) == "2026-12-04")
kiem("ranh gioi nam: moc den dung", m is not None and m.group(2) == "2027-01-03")

# 2) tieu de CSV co cot trung ten (hong tay) -> kiem_file phai SAI, khong lang le doc thieu cot
cols = list(bt.COLUMNS)
hdr_trung = cols[:5] + ["chi_so"] + cols[5:]  # "chi_so" xuat hien 2 lan
vals = ["1", "FAC01", "2026-07-02", "CA01", "san_luong", "ty_le_loi_tp", "sp", "999", "30", "5", "15", "10",
        "tăng", "có", "src", "", "", ""]
raw = b"\xef\xbb\xbf" + (",".join(hdr_trung) + "\n" + ",".join(vals) + "\n").encode("utf-8")
d = tempfile.mkdtemp()
try:
    p = os.path.join(d, "trung_cot.csv")
    with open(p, "wb") as fh:
        fh.write(raw)
    errs = bt.kiem_file(p, run=lambda sql: [])
finally:
    import shutil
    shutil.rmtree(d)
kiem("tieu de trung cot: kiem_file bao SAI (khong lang le mat cot)", bool(errs))
kiem("tieu de trung cot: loi neu ro 'tieu de'", any("tieu de" in e for e in errs))

# 3) bang SQL rong -> xuat() khong vang, tra 0 dong
rows, tk = bt.xuat(lambda sql: [], D(2026, 7, 1), D(2026, 7, 31), hom_nay=D(2026, 8, 15))
kiem("bang rong: xuat tra 0 dong", rows == [])
kiem("bang rong: thong ke dung dang (khong KeyError)",
     set(tk) == {"am", "khong_nen", "da_cham", "ung_vien", "bo_qua"} and tk["da_cham"] == 0)

# 4) cham() thuan phong thu truoc nha_may la (khong thuoc FAC01/DJVN1) - khong duoc vang
rows_la = [{"factory": "공장1", "line_id": 9, "line_code": "K1", "date": D(2026, 7, 1), "work_minutes": 480,
            "line_loss_minutes": 0, "out_qty": 100, "defect_qty_manual": 1, "night_scan_no_calendar": False,
            "may_co": None, "may_phut": None, "lk_co": None, "lk_lan": None}]
try:
    out_la, tk_la = bt.cham(rows_la, D(2026, 7, 1), D(2026, 7, 1))
    kiem("nha_may la: cham() khong vang (0 nen -> 0 ung vien)", out_la == [] and tk_la["da_cham"] == 0)
except Exception as e:  # noqa: BLE001
    loi.append("nha_may la: cham() vang %r" % e)
    ca += 1

print("%d/%d ca dung" % (ca - len(loi), ca))
if loi:
    print("HONG — %d loi" % len(loi))
    for e in loi:
        print("  SAI", e)
    sys.exit(1)
print("DAT — 0 loi")
